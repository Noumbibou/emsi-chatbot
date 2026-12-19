import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/foundation.dart' show kDebugMode;
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:record/record.dart';

import '../config/api_config.dart';
import '../models/chat_models.dart';
import '../services/chat_api.dart';

class ChatPage extends StatefulWidget {
  const ChatPage({super.key, this.api, this.initialQuestion});

  final ChatApi? api;
  final String? initialQuestion;

  @override
  State<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends State<ChatPage> {
  static final _greeting = ChatMessage(
    text:
        'Bonjour ! Je suis l’assistant de l’EMSI. '
        'Posez-moi vos questions sur l’école.',
    isUser: false,
  );

  late final _api = widget.api ?? ChatApi();
  final _picker = ImagePicker();
  final _controller = TextEditingController();
  final _scroll = ScrollController();
  final _scaffoldKey = GlobalKey<ScaffoldState>();
  List<ChatMessage> _messages = [_greeting];
  List<Conversation> _conversations = [];
  Conversation? _activeConversation;
  bool _loading = false;
  bool _loadingConversations = true;
  bool _switchingConversation = false;
  bool _recordingAudio = false;
  String? _conversationError;
  Uint8List? _selectedImageBytes;
  AudioRecorder? _recorder;
  StreamSubscription<Uint8List>? _audioSubscription;
  BytesBuilder _recordedAudio = BytesBuilder(copy: false);
  int _recordedAudioLength = 0;
  bool _recordingTooLarge = false;

  static const _maxAudioBytes = 10 * 1024 * 1024 - 44;
  static const _audioSampleRate = 16000;

  @override
  void dispose() {
    _controller.dispose();
    _scroll.dispose();
    unawaited(_audioSubscription?.cancel());
    final recorder = _recorder;
    if (recorder != null) unawaited(recorder.dispose());
    super.dispose();
  }

  @override
  void initState() {
    super.initState();
    unawaited(_initializeAndSendInitialQuestion());
  }

  Future<void> _initializeAndSendInitialQuestion() async {
    await _initializeConversations();
    final question = widget.initialQuestion?.trim();
    if (!mounted ||
        question == null ||
        question.isEmpty ||
        _activeConversation == null) {
      return;
    }
    _controller.text = question;
    await _send();
  }

  Future<void> _initializeConversations() async {
    try {
      var conversations = await _api.listConversations();
      if (conversations.isEmpty) {
        final firstConversation = await _api.createConversation();
        conversations = [firstConversation];
      }
      if (!mounted) return;
      setState(() {
        _conversations = conversations;
        _loadingConversations = false;
        _conversationError = null;
      });
      await _openConversation(conversations.first, closeDrawer: false);
    } on ChatApiException catch (error) {
      if (!mounted) return;
      setState(() {
        _loadingConversations = false;
        _conversationError = error.message;
      });
      _showNewConversationError(error.message);
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loadingConversations = false;
        _conversationError = 'Impossible de charger vos discussions.';
      });
      _showNewConversationError(
        'Impossible de charger vos discussions enregistrées.',
      );
    }
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(
          _scroll.position.maxScrollExtent,
          duration: const Duration(milliseconds: 150),
          curve: Curves.easeOut,
        );
      }
    });
  }

  Future<void> _pickImage() async {
    if (_loading || _recordingAudio) return;
    final XFile? picked = await _picker.pickImage(source: ImageSource.gallery);
    if (picked == null) return;
    final bytes = await picked.readAsBytes();
    if (!mounted) return;
    setState(() => _selectedImageBytes = bytes);
  }

  Future<void> _toggleAudioRecording() async {
    if (_recordingAudio) {
      await _finishAudioRecording();
      return;
    }
    if (_loading || _switchingConversation || _selectedImageBytes != null) {
      return;
    }

    try {
      final recorder = _recorder ??= AudioRecorder();
      if (!await recorder.hasPermission()) {
        debugPrint('[audio] microphone permission denied or unavailable');
        _showAudioError('Autorisez l’accès au microphone pour enregistrer.');
        return;
      }
      _recordedAudio = BytesBuilder(copy: false);
      _recordedAudioLength = 0;
      _recordingTooLarge = false;
      final stream = await recorder.startStream(
        const RecordConfig(
          encoder: AudioEncoder.pcm16bits,
          sampleRate: _audioSampleRate,
          numChannels: 1,
        ),
      );
      _audioSubscription = stream.listen(
        (chunk) {
          if (_recordingTooLarge) return;
          if (_recordedAudioLength + chunk.length > _maxAudioBytes) {
            _recordingTooLarge = true;
            unawaited(_stopRecordingAfterLimit());
            return;
          }
          _recordedAudio.add(chunk);
          _recordedAudioLength += chunk.length;
        },
        onError: (Object error, StackTrace stackTrace) {
          debugPrint('[audio] stream failed: $error\n$stackTrace');
          _showAudioError('L’enregistrement audio a échoué.');
          unawaited(_stopRecordingAfterFailure());
        },
      );
      if (mounted) setState(() => _recordingAudio = true);
    } catch (error, stackTrace) {
      debugPrint('[audio] microphone start failed: $error\n$stackTrace');
      _showAudioError(
        kDebugMode
            ? 'Impossible de démarrer le microphone : $error'
            : 'Impossible de démarrer le microphone.',
      );
    }
  }

  Future<void> _stopRecordingAfterLimit() async {
    try {
      await _recorder?.stop();
      await _audioSubscription?.cancel();
      _audioSubscription = null;
    } catch (error, stackTrace) {
      debugPrint(
        '[audio] microphone stop after size limit failed: $error\n$stackTrace',
      );
      _showAudioError('Impossible d’arrêter le microphone.');
    }
    if (!mounted) return;
    setState(() => _recordingAudio = false);
    _showAudioError('L’audio dépasse la limite de 10 Mo.');
  }

  Future<void> _stopRecordingAfterFailure() async {
    try {
      await _recorder?.stop();
      await _audioSubscription?.cancel();
    } catch (error, stackTrace) {
      debugPrint(
        '[audio] microphone stop after stream failure failed: $error\n$stackTrace',
      );
      _showAudioError('Impossible d’arrêter le microphone.');
    } finally {
      _audioSubscription = null;
      if (mounted) setState(() => _recordingAudio = false);
    }
  }

  Future<void> _finishAudioRecording() async {
    final recorder = _recorder;
    if (recorder == null) return;
    try {
      await recorder.stop();
      await _audioSubscription?.cancel();
      _audioSubscription = null;
      if (!mounted) return;
      setState(() => _recordingAudio = false);
      if (_recordingTooLarge) {
        _showAudioError('L’audio dépasse la limite de 10 Mo.');
        return;
      }
      final pcmBytes = _recordedAudio.takeBytes();
      if (pcmBytes.isEmpty) {
        _showAudioError('Aucune voix n’a été enregistrée.');
        return;
      }
      await _send(audioBytes: _pcmAsWav(pcmBytes));
    } catch (error, stackTrace) {
      if (mounted) setState(() => _recordingAudio = false);
      debugPrint('[audio] recording finish failed: $error\n$stackTrace');
      _showAudioError('Impossible de terminer l’enregistrement.');
    }
  }

  Uint8List _pcmAsWav(Uint8List pcmBytes) {
    final header = ByteData(44)
      ..setUint32(0, 0x46464952, Endian.little)
      ..setUint32(4, 36 + pcmBytes.length, Endian.little)
      ..setUint32(8, 0x45564157, Endian.little)
      ..setUint32(12, 0x20746d66, Endian.little)
      ..setUint32(16, 16, Endian.little)
      ..setUint16(20, 1, Endian.little)
      ..setUint16(22, 1, Endian.little)
      ..setUint32(24, _audioSampleRate, Endian.little)
      ..setUint32(28, _audioSampleRate * 2, Endian.little)
      ..setUint16(32, 2, Endian.little)
      ..setUint16(34, 16, Endian.little)
      ..setUint32(36, 0x61746164, Endian.little)
      ..setUint32(40, pcmBytes.length, Endian.little);
    return Uint8List.fromList([...header.buffer.asUint8List(), ...pcmBytes]);
  }

  void _showAudioError(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> _send({Uint8List? audioBytes}) async {
    final question = _controller.text.trim();
    final imageToSend = _selectedImageBytes;

    if ((question.isEmpty && imageToSend == null && audioBytes == null) ||
        _loading ||
        _recordingAudio ||
        _switchingConversation ||
        _activeConversation == null) {
      return;
    }

    final displayQuestion = question.isNotEmpty
        ? question
        : audioBytes != null
        ? 'Transcription du message vocal en cours…'
        : 'Analyse cette image par rapport à la brochure EMSI.';

    final reply = ChatMessage(text: '', isUser: false);
    final userMessage = ChatMessage(
      text: displayQuestion,
      isUser: true,
      userImageBytes: imageToSend,
      hadAudio: audioBytes != null,
    );
    setState(() {
      _messages.add(userMessage);
      _messages.add(reply);
      _loading = true;
      _selectedImageBytes = null;
    });
    _controller.clear();
    _scrollToBottom();

    try {
      await for (final chunk in _api.askStream(
        question,
        imageBytes: imageToSend,
        audioBytes: audioBytes,
        audioMime: 'audio/wav',
        sessionId: _activeConversation!.id,
      )) {
        if (!mounted) return;
        setState(() {
          if (chunk.step != null) reply.step = chunk.step;
          if (chunk.transcript != null) {
            userMessage.text = question.isEmpty
                ? chunk.transcript!
                : '$question\n\n${chunk.transcript}';
          }
          if (chunk.token != null) {
            reply.text += chunk.token!;
            reply.step = null;
          }
          if (chunk.sources != null) reply.sources = chunk.sources!;
          if (chunk.images != null) reply.images = chunk.images!;
        });
        _scrollToBottom();
      }
      if (mounted && reply.text.trim().isEmpty) {
        setState(() => reply.text = 'Je n’ai pas pu générer de réponse.');
      }
    } on ChatApiException catch (e) {
      _showError(reply, e.message);
    } catch (_) {
      _showError(reply, 'Une erreur inattendue est survenue.');
    } finally {
      if (mounted) {
        setState(() => _loading = false);
        _scrollToBottom();
        _refreshConversationList();
      }
    }
  }

  Future<void> _refreshConversationList() async {
    try {
      final conversations = await _api.listConversations();
      if (!mounted) return;
      setState(() => _conversations = conversations);
    } on ChatApiException catch (error) {
      _showNewConversationError(error.message);
    } catch (_) {
      _showNewConversationError('Impossible d’actualiser vos discussions.');
    }
  }

  Future<void> _retryLoadingConversations() async {
    setState(() {
      _loadingConversations = true;
      _conversationError = null;
    });
    await _initializeConversations();
  }

  Future<void> _newConversation() async {
    if (_recordingAudio) {
      _showAudioError(
        'Terminez l’enregistrement avant de changer de discussion.',
      );
      return;
    }
    try {
      final conversation = await _api.createConversation();
      if (!mounted) return;
      setState(() {
        _conversations = [conversation, ..._conversations];
        _activeConversation = conversation;
        _messages = [_greeting];
        _selectedImageBytes = null;
        _controller.clear();
      });
      _scaffoldKey.currentState?.closeDrawer();
    } on ChatApiException catch (error) {
      _showNewConversationError(error.message);
    } catch (_) {
      _showNewConversationError(
        'Impossible de démarrer une nouvelle conversation.',
      );
    }
  }

  Future<void> _openConversation(
    Conversation conversation, {
    bool closeDrawer = true,
  }) async {
    if (_loading || _recordingAudio || _switchingConversation) return;
    setState(() => _switchingConversation = true);
    try {
      final messages = await _api.loadMessages(conversation.id);
      if (!mounted) return;
      setState(() {
        _activeConversation = conversation;
        _messages = messages.isEmpty ? [_greeting] : messages;
        _selectedImageBytes = null;
        _controller.clear();
        _switchingConversation = false;
      });
      if (closeDrawer) _scaffoldKey.currentState?.closeDrawer();
      _scrollToBottom();
    } on ChatApiException catch (error) {
      if (!mounted) return;
      setState(() => _switchingConversation = false);
      _showNewConversationError(error.message);
    } catch (_) {
      if (!mounted) return;
      setState(() => _switchingConversation = false);
      _showNewConversationError('Impossible d’ouvrir cette discussion.');
    }
  }

  Future<void> _deleteConversation(Conversation conversation) async {
    if (_recordingAudio) {
      _showAudioError(
        'Terminez l’enregistrement avant de changer de discussion.',
      );
      return;
    }
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Supprimer cette discussion ?'),
        content: const Text('Cette action supprimera aussi ses messages.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Supprimer'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await _api.deleteConversation(conversation.id);
      if (!mounted) return;
      final remaining = _conversations
          .where((item) => item.id != conversation.id)
          .toList();
      setState(() => _conversations = remaining);
      if (_activeConversation?.id == conversation.id) {
        if (remaining.isEmpty) {
          await _newConversation();
        } else {
          await _openConversation(remaining.first);
        }
      }
    } on ChatApiException catch (error) {
      _showNewConversationError(error.message);
    }
  }

  void _showNewConversationError(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
  }

  void _showError(ChatMessage reply, String message) {
    if (!mounted) return;
    setState(() {
      if (reply.text.isEmpty) {
        reply.text = message;
        reply.isError = true;
      } else {
        reply.text = '${reply.text}\n\n[$message]';
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final isWide = MediaQuery.sizeOf(context).width >= 900;
    return Scaffold(
      key: _scaffoldKey,
      drawer: isWide ? null : Drawer(child: SafeArea(child: _buildSidebar())),
      appBar: AppBar(
        backgroundColor: const Color(0xFF006B5F),
        title: const Row(
          children: [
            _BotAvatar(size: 38),
            SizedBox(width: 11),
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'EMSI ChatBot',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                ),
                SizedBox(height: 2),
                Row(
                  children: [
                    Icon(Icons.circle, size: 7, color: Color(0xFF8EE6A0)),
                    SizedBox(width: 5),
                    Text(
                      'En ligne',
                      style: TextStyle(fontSize: 11, color: Colors.white70),
                    ),
                  ],
                ),
              ],
            ),
          ],
        ),
      ),
      body: isWide
          ? Row(
              children: [
                SizedBox(width: 290, child: _buildSidebar()),
                const VerticalDivider(width: 1, thickness: 1),
                Expanded(child: _buildChatBody()),
              ],
            )
          : _buildChatBody(),
    );
  }

  Widget _buildSidebar() {
    return Container(
      color: const Color(0xFFF9FBFC),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 20, 16, 14),
            child: FilledButton.icon(
              onPressed:
                  _loading || _switchingConversation || _loadingConversations
                  ? null
                  : _newConversation,
              icon: const Icon(Icons.add),
              label: const Text('Nouvelle discussion'),
              style: FilledButton.styleFrom(
                alignment: Alignment.centerLeft,
                padding: const EdgeInsets.symmetric(
                  horizontal: 14,
                  vertical: 14,
                ),
              ),
            ),
          ),
          const Padding(
            padding: EdgeInsets.fromLTRB(18, 8, 18, 8),
            child: Text(
              'RÉCENTES',
              style: TextStyle(
                color: Color(0xFF71818D),
                fontSize: 11,
                fontWeight: FontWeight.w800,
                letterSpacing: 1.1,
              ),
            ),
          ),
          Expanded(
            child: _loadingConversations
                ? const Center(child: CircularProgressIndicator())
                : ListView.builder(
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                    itemCount: _conversations.length,
                    itemBuilder: (context, index) {
                      final conversation = _conversations[index];
                      final selected =
                          _activeConversation?.id == conversation.id;
                      return Padding(
                        padding: const EdgeInsets.symmetric(vertical: 2),
                        child: Material(
                          color: Colors.transparent,
                          child: ListTile(
                            dense: true,
                            selected: selected,
                            selectedTileColor: const Color(0xFFE4F3F0),
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(12),
                            ),
                            leading: const Icon(
                              Icons.chat_bubble_outline_rounded,
                              size: 19,
                            ),
                            title: Text(
                              conversation.title,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 13,
                                fontWeight: selected
                                    ? FontWeight.w700
                                    : FontWeight.w500,
                              ),
                            ),
                            subtitle: Text(
                              _conversationDate(conversation.updatedAt),
                              style: const TextStyle(fontSize: 11),
                            ),
                            trailing: PopupMenuButton<String>(
                              tooltip: 'Options de la discussion',
                              onSelected: (action) {
                                if (action == 'delete') {
                                  _deleteConversation(conversation);
                                }
                              },
                              itemBuilder: (context) => const [
                                PopupMenuItem(
                                  value: 'delete',
                                  child: Text('Supprimer'),
                                ),
                              ],
                            ),
                            onTap: selected
                                ? () => _scaffoldKey.currentState?.closeDrawer()
                                : () => _openConversation(conversation),
                          ),
                        ),
                      );
                    },
                  ),
          ),
          const Divider(height: 1),
          const Padding(
            padding: EdgeInsets.all(14),
            child: Text(
              'Vos discussions sont synchronisées avec votre compte.',
              style: TextStyle(color: Color(0xFF71818D), fontSize: 11),
            ),
          ),
        ],
      ),
    );
  }

  String _conversationDate(DateTime date) {
    final local = date.toLocal();
    final now = DateTime.now();
    if (local.year == now.year &&
        local.month == now.month &&
        local.day == now.day) {
      return 'Aujourd’hui';
    }
    final yesterday = now.subtract(const Duration(days: 1));
    if (local.year == yesterday.year &&
        local.month == yesterday.month &&
        local.day == yesterday.day) {
      return 'Hier';
    }
    return '${local.day.toString().padLeft(2, '0')}/'
        '${local.month.toString().padLeft(2, '0')}/${local.year}';
  }

  Widget _buildChatBody() {
    return Column(
      children: [
        Expanded(
          child: Container(
            decoration: const BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                colors: [Color(0xFFF3F8FA), Color(0xFFEAF3F6)],
              ),
            ),
            child: _activeConversation == null
                ? Center(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          _loadingConversations
                              ? 'Chargement de vos discussions…'
                              : _conversationError ??
                                    'Aucune discussion sélectionnée.',
                          textAlign: TextAlign.center,
                        ),
                        if (!_loadingConversations) ...[
                          const SizedBox(height: 12),
                          FilledButton(
                            onPressed: _retryLoadingConversations,
                            child: const Text('Réessayer'),
                          ),
                        ],
                      ],
                    ),
                  )
                : ListView.builder(
                    controller: _scroll,
                    padding: const EdgeInsets.fromLTRB(14, 18, 14, 18),
                    itemCount: _messages.length,
                    itemBuilder: (context, i) {
                      final m = _messages[i];
                      final waitingFirstToken =
                          _loading &&
                          i == _messages.length - 1 &&
                          !m.isUser &&
                          m.text.isEmpty &&
                          m.images.isEmpty;
                      if (waitingFirstToken) {
                        if (m.step != null) {
                          return _AgentStepBubble(step: m.step!);
                        }
                        return const _TypingBubble();
                      }
                      return _MessageBubble(message: m);
                    },
                  ),
          ),
        ),
        if (_selectedImageBytes != null)
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
            alignment: Alignment.centerLeft,
            child: Stack(
              children: [
                ClipRRect(
                  borderRadius: BorderRadius.circular(14),
                  child: Image.memory(
                    _selectedImageBytes!,
                    height: 80,
                    width: 80,
                    fit: BoxFit.cover,
                  ),
                ),
                Positioned(
                  top: 0,
                  right: 0,
                  child: GestureDetector(
                    onTap: () => setState(() => _selectedImageBytes = null),
                    child: const CircleAvatar(
                      radius: 11,
                      backgroundColor: Colors.black54,
                      child: Icon(Icons.close, size: 14, color: Colors.white),
                    ),
                  ),
                ),
              ],
            ),
          ),
        SafeArea(
          child: Container(
            color: Colors.white,
            padding: const EdgeInsets.fromLTRB(10, 10, 10, 10),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                IconButton(
                  tooltip: 'Choisir une image',
                  onPressed:
                      _loading ||
                          _recordingAudio ||
                          _switchingConversation ||
                          _loadingConversations ||
                          _activeConversation == null
                      ? null
                      : _pickImage,
                  color: const Color(0xFF71818D),
                  icon: const Icon(Icons.attach_file_rounded),
                ),
                IconButton(
                  tooltip: _recordingAudio
                      ? 'Arrêter et envoyer'
                      : 'Enregistrer un message vocal',
                  onPressed:
                      _loading ||
                          _switchingConversation ||
                          _loadingConversations ||
                          _activeConversation == null ||
                          (_selectedImageBytes != null && !_recordingAudio)
                      ? null
                      : _toggleAudioRecording,
                  color: _recordingAudio
                      ? const Color(0xFFD63838)
                      : const Color(0xFF71818D),
                  icon: Icon(
                    _recordingAudio
                        ? Icons.stop_circle_rounded
                        : Icons.mic_none,
                  ),
                ),
                Expanded(
                  child: Container(
                    decoration: BoxDecoration(
                      color: const Color(0xFFF8FAFB),
                      border: Border.all(color: const Color(0xFFE5EBEF)),
                      borderRadius: BorderRadius.circular(24),
                    ),
                    child: TextField(
                      controller: _controller,
                      enabled:
                          !_loading &&
                          !_recordingAudio &&
                          !_switchingConversation &&
                          !_loadingConversations &&
                          _activeConversation != null,
                      minLines: 1,
                      maxLines: 4,
                      textInputAction: TextInputAction.send,
                      onSubmitted: (_) => _send(),
                      decoration: InputDecoration(
                        hintText: _recordingAudio
                            ? 'Enregistrement… touchez arrêter pour envoyer'
                            : 'Posez votre question…',
                        filled: false,
                        border: InputBorder.none,
                        enabledBorder: InputBorder.none,
                        focusedBorder: InputBorder.none,
                        contentPadding: EdgeInsets.symmetric(
                          horizontal: 16,
                          vertical: 12,
                        ),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                SizedBox(
                  height: 46,
                  width: 46,
                  child: IconButton.filled(
                    onPressed:
                        _loading ||
                            _recordingAudio ||
                            _switchingConversation ||
                            _loadingConversations ||
                            _activeConversation == null
                        ? null
                        : _send,
                    style: IconButton.styleFrom(
                      backgroundColor: const Color(0xFF008C79),
                      foregroundColor: Colors.white,
                    ),
                    icon: const Icon(Icons.send_rounded, size: 20),
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _MessageBubble extends StatelessWidget {
  final ChatMessage message;
  const _MessageBubble({required this.message});

  String _pages(List<Source> sources) {
    final pages = sources.map((s) => s.page).toSet().toList()..sort();
    return pages.join(', ');
  }

  @override
  Widget build(BuildContext context) {
    final isUser = message.isUser;
    final bg = message.isError
        ? const Color(0xFFFFE6E4)
        : isUser
        ? const Color(0xFFBDECC8)
        : Colors.white;
    final fg = message.isError
        ? const Color(0xFF8A2821)
        : const Color(0xFF263940);

    return Align(
      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          if (!isUser) ...[
            const Padding(
              padding: EdgeInsets.only(right: 7, bottom: 3),
              child: _BotAvatar(size: 28),
            ),
          ],
          Flexible(
            child: Container(
              margin: const EdgeInsets.symmetric(vertical: 5),
              padding: const EdgeInsets.all(13),
              constraints: BoxConstraints(
                maxWidth: MediaQuery.of(context).size.width * 0.78,
              ),
              decoration: BoxDecoration(
                color: bg,
                borderRadius: BorderRadius.only(
                  topLeft: const Radius.circular(18),
                  topRight: const Radius.circular(18),
                  bottomLeft: Radius.circular(isUser ? 18 : 5),
                  bottomRight: Radius.circular(isUser ? 5 : 18),
                ),
                boxShadow: [
                  BoxShadow(
                    color: const Color(0xFF15343D).withValues(alpha: 0.06),
                    blurRadius: 12,
                    offset: const Offset(0, 4),
                  ),
                ],
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (message.userImageBytes != null) ...[
                    ClipRRect(
                      borderRadius: BorderRadius.circular(12),
                      child: Image.memory(
                        message.userImageBytes!,
                        height: 160,
                        fit: BoxFit.cover,
                      ),
                    ),
                    const SizedBox(height: 8),
                  ] else if (message.hadAudio) ...[
                    const Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(Icons.mic_none, size: 16),
                        SizedBox(width: 6),
                        Text(
                          'Message vocal transcrit',
                          style: TextStyle(fontSize: 12),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                  ] else if (message.hadImage) ...[
                    const Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(Icons.image_outlined, size: 16),
                        SizedBox(width: 6),
                        Text(
                          'Image jointe (fichier non archivé)',
                          style: TextStyle(fontSize: 12),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                  ],
                  if (message.text.isNotEmpty)
                    SelectableText(message.text, style: TextStyle(color: fg)),
                  if (message.images.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: message.images.map((img) {
                        final imgUrl = '${ApiConfig.baseUrl}${img.url}';
                        return Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            ClipRRect(
                              borderRadius: BorderRadius.circular(10),
                              child: Image.network(
                                imgUrl,
                                height: 130,
                                width: 180,
                                fit: BoxFit.cover,
                                errorBuilder: (_, _, _) => Container(
                                  height: 130,
                                  width: 180,
                                  color: Colors.black12,
                                  alignment: Alignment.center,
                                  child: const Text('Image indisponible'),
                                ),
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              'Page ${img.page} (${img.file})',
                              style: TextStyle(
                                color: fg.withValues(alpha: 0.75),
                                fontSize: 11,
                              ),
                            ),
                          ],
                        );
                      }).toList(),
                    ),
                  ],
                  if (message.sources.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    Text(
                      'Sources : pages ${_pages(message.sources)}',
                      style: TextStyle(
                        color: fg.withValues(alpha: 0.7),
                        fontSize: 12,
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _BotAvatar extends StatelessWidget {
  const _BotAvatar({required this.size});

  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: const BoxDecoration(
        color: Colors.white,
        shape: BoxShape.circle,
      ),
      alignment: Alignment.center,
      child: Text(
        'EMSI',
        style: TextStyle(
          color: const Color(0xFF008C79),
          fontSize: size * 0.25,
          fontWeight: FontWeight.w800,
        ),
      ),
    );
  }
}

class _TypingBubble extends StatelessWidget {
  const _TypingBubble();

  @override
  Widget build(BuildContext context) {
    return const Align(
      alignment: Alignment.centerLeft,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Padding(
            padding: EdgeInsets.only(right: 7, bottom: 3),
            child: _BotAvatar(size: 28),
          ),
          DecoratedBox(
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.all(Radius.circular(18)),
            ),
            child: Padding(
              padding: EdgeInsets.symmetric(horizontal: 14, vertical: 11),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                  SizedBox(width: 10),
                  Text('L’assistant réfléchit…'),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _AgentStepBubble extends StatelessWidget {
  const _AgentStepBubble({required this.step});

  final AgentStep step;

  String get _label {
    final action = switch (step.tool) {
      'search_brochure' => 'Recherche dans la brochure',
      'search_images_by_text' ||
      'search_images_by_caption' => 'Recherche d’images',
      'match_uploaded_image' => 'Analyse de l’image envoyée',
      _ => 'Recherche en cours',
    };
    return step.status == 'completed'
        ? '$action terminée, préparation de la réponse…'
        : '$action…';
  }

  @override
  Widget build(BuildContext context) {
    final completed = step.status == 'completed';
    return Align(
      alignment: Alignment.centerLeft,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Padding(
            padding: EdgeInsets.only(right: 7, bottom: 3),
            child: _BotAvatar(size: 28),
          ),
          Container(
            margin: const EdgeInsets.symmetric(vertical: 5),
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(18),
              boxShadow: [
                BoxShadow(
                  color: const Color(0xFF15343D).withValues(alpha: 0.06),
                  blurRadius: 12,
                  offset: const Offset(0, 4),
                ),
              ],
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (completed)
                  const Icon(
                    Icons.check_circle_outline,
                    size: 17,
                    color: Color(0xFF008C79),
                  )
                else
                  const SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                const SizedBox(width: 10),
                Text(_label),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
