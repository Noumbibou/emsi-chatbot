import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:smart_app_william/models/chat_models.dart';
import 'package:smart_app_william/screens/chat_page.dart';
import 'package:smart_app_william/screens/home_page.dart';
import 'package:smart_app_william/services/chat_api.dart';

class FakeChatApi extends ChatApi {
  final List<String> askedQuestions = [];

  final List<Conversation> conversations = [
    Conversation(
      id: 'conversation-new',
      title: 'Les filières EMSI',
      updatedAt: DateTime(2026, 12, 19),
    ),
    Conversation(
      id: 'conversation-old',
      title: 'La vie étudiante',
      updatedAt: DateTime(2026, 12, 18),
    ),
  ];

  @override
  Future<List<Conversation>> listConversations() async =>
      List.of(conversations);

  @override
  Future<Conversation> createConversation() async {
    final conversation = Conversation(
      id: 'conversation-${conversations.length}',
      title: 'Nouvelle discussion',
      updatedAt: DateTime.now(),
    );
    conversations.insert(0, conversation);
    return conversation;
  }

  @override
  Future<List<ChatMessage>> loadMessages(String conversationId) async => [
    ChatMessage(
      text: conversationId == 'conversation-old'
          ? 'Réponse de la discussion étudiante'
          : 'Réponse sur les filières',
      isUser: false,
    ),
  ];

  @override
  Future<void> deleteConversation(String conversationId) async {
    conversations.removeWhere(
      (conversation) => conversation.id == conversationId,
    );
  }

  @override
  Stream<ChatChunk> askStream(
    String question, {
    Uint8List? imageBytes,
    Uint8List? audioBytes,
    String audioMime = 'audio/wav',
    String? sessionId,
  }) async* {
    askedQuestions.add(question);
    yield const ChatChunk(token: 'Réponse du chatbot');
  }
}

void main() {
  test('restaure le marqueur d’un message vocal transcrit', () {
    final message = chatMessageFromJson({
      'role': 'user',
      'content': 'Question transcrite',
      'metadata': {'has_audio': true},
    });

    expect(message.text, 'Question transcrite');
    expect(message.hadAudio, isTrue);
  });

  testWidgets('affiche le contrôle d’enregistrement vocal', (tester) async {
    await tester.pumpWidget(MaterialApp(home: ChatPage(api: FakeChatApi())));
    await tester.pumpAndSettle();

    expect(find.byTooltip('Enregistrer un message vocal'), findsOneWidget);
  });

  testWidgets('la suggestion filières envoie sa question au chatbot', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1366, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = FakeChatApi();
    const question = 'Quelles sont les filières disponibles à l’EMSI ?';
    await tester.pumpWidget(
      MaterialApp(
        home: const HomePage(email: 'alice.test@emsi.ma'),
        routes: {
          '/chat': (context) {
            final argument = ModalRoute.of(context)?.settings.arguments;
            return ChatPage(
              api: api,
              initialQuestion: argument is String ? argument : null,
            );
          },
        },
      ),
    );
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Les filières disponibles'));
    await tester.tap(find.text('Les filières disponibles'));
    await tester.pumpAndSettle();

    expect(api.askedQuestions, [question]);
    expect(find.text(question), findsOneWidget);
    expect(find.text('Réponse du chatbot'), findsOneWidget);
  });

  testWidgets('la suggestion programmes envoie sa question au chatbot', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1366, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = FakeChatApi();
    const question =
        'Quels sont les programmes de formation proposés à l’EMSI ?';
    await tester.pumpWidget(
      MaterialApp(
        home: const HomePage(email: 'alice.test@emsi.ma'),
        routes: {
          '/chat': (context) {
            final argument = ModalRoute.of(context)?.settings.arguments;
            return ChatPage(
              api: api,
              initialQuestion: argument is String ? argument : null,
            );
          },
        },
      ),
    );
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Les programmes'));
    await tester.tap(find.text('Les programmes'));
    await tester.pumpAndSettle();

    expect(api.askedQuestions, [question]);
    expect(find.text(question), findsOneWidget);
    expect(find.text('Réponse du chatbot'), findsOneWidget);
  });

  testWidgets('affiche l’historique latéral et ouvre une discussion', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(MaterialApp(home: ChatPage(api: FakeChatApi())));
    await tester.pumpAndSettle();

    expect(find.text('Nouvelle discussion'), findsOneWidget);
    expect(find.text('Les filières EMSI'), findsOneWidget);
    expect(find.text('La vie étudiante'), findsOneWidget);

    await tester.tap(find.text('La vie étudiante'));
    await tester.pumpAndSettle();

    expect(find.text('Réponse de la discussion étudiante'), findsOneWidget);
  });

  testWidgets('crée une nouvelle discussion depuis la navigation mobile', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = FakeChatApi();

    await tester.pumpWidget(MaterialApp(home: ChatPage(api: api)));
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.menu));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Nouvelle discussion').first);
    await tester.pumpAndSettle();

    expect(api.conversations, hasLength(3));
    expect(
      find.text(
        'Bonjour ! Je suis l’assistant de l’EMSI. Posez-moi vos questions sur l’école.',
      ),
      findsOneWidget,
    );
  });
}
