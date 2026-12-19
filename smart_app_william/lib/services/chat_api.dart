import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:supabase_flutter/supabase_flutter.dart';

import '../config/api_config.dart';
import '../models/chat_models.dart';
import '../models/dashboard_models.dart';
import 'http_client_factory.dart'
    if (dart.library.js_interop) 'http_client_factory_web.dart';

class ChatApiException implements Exception {
  final String message;
  ChatApiException(this.message);

  @override
  String toString() => message;
}

class ChatApi {
  Uri _uri(String path) =>
      Uri.parse('${ApiConfig.baseUrl.replaceFirst(RegExp(r'/$'), '')}/$path');

  Map<String, String> _headers({bool json = false}) {
    final accessToken =
        Supabase.instance.client.auth.currentSession?.accessToken;
    if (accessToken == null || accessToken.isEmpty) {
      throw ChatApiException('Votre session a expiré. Reconnectez-vous.');
    }
    return {
      'Authorization': 'Bearer $accessToken',
      if (json) 'Content-Type': 'application/json; charset=utf-8',
    };
  }

  String _serverErrorMessage(int statusCode, String body) {
    try {
      final data = jsonDecode(body);
      if (data is Map<String, dynamic> && data['detail'] is String) {
        return data['detail'] as String;
      }
    } on FormatException {
      // Fall back to the HTTP status when the server does not return JSON.
    }
    return 'Erreur du serveur ($statusCode).';
  }

  Future<List<Conversation>> listConversations() async {
    final client = createHttpClient();
    try {
      final response = await client
          .get(_uri('conversations'), headers: _headers())
          .timeout(const Duration(seconds: 30));
      if (response.statusCode != 200) {
        throw ChatApiException(
          'Impossible de charger les discussions (${response.statusCode}).',
        );
      }
      final rows = jsonDecode(utf8.decode(response.bodyBytes)) as List<dynamic>;
      return rows
          .map((row) => Conversation.fromJson(row as Map<String, dynamic>))
          .toList();
    } on TimeoutException {
      throw ChatApiException('Le serveur met trop de temps à répondre.');
    } on http.ClientException {
      throw ChatApiException('Impossible de joindre le serveur.');
    } on FormatException {
      throw ChatApiException('Liste des discussions illisible.');
    } finally {
      client.close();
    }
  }

  Future<Conversation> createConversation() async {
    final client = createHttpClient();
    try {
      final response = await client
          .post(
            _uri('conversations'),
            headers: _headers(json: true),
            body: '{}',
          )
          .timeout(const Duration(seconds: 30));
      if (response.statusCode != 201) {
        throw ChatApiException(
          'Impossible de créer une discussion (${response.statusCode}).',
        );
      }
      return Conversation.fromJson(
        jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>,
      );
    } on TimeoutException {
      throw ChatApiException('Le serveur met trop de temps à répondre.');
    } on http.ClientException {
      throw ChatApiException('Impossible de joindre le serveur.');
    } on FormatException {
      throw ChatApiException('Réponse de création de discussion illisible.');
    } finally {
      client.close();
    }
  }

  Future<List<ChatMessage>> loadMessages(String conversationId) async {
    final client = createHttpClient();
    try {
      final response = await client
          .get(
            _uri('conversations/$conversationId/messages'),
            headers: _headers(),
          )
          .timeout(const Duration(seconds: 30));
      if (response.statusCode != 200) {
        throw ChatApiException(
          'Impossible de charger cette discussion (${response.statusCode}).',
        );
      }
      final rows = jsonDecode(utf8.decode(response.bodyBytes)) as List<dynamic>;
      return rows
          .map((row) => chatMessageFromJson(row as Map<String, dynamic>))
          .toList();
    } on TimeoutException {
      throw ChatApiException('Le serveur met trop de temps à répondre.');
    } on http.ClientException {
      throw ChatApiException('Impossible de joindre le serveur.');
    } on FormatException {
      throw ChatApiException('Messages de discussion illisibles.');
    } finally {
      client.close();
    }
  }

  Future<void> deleteConversation(String conversationId) async {
    final client = createHttpClient();
    try {
      final response = await client
          .delete(_uri('conversations/$conversationId'), headers: _headers())
          .timeout(const Duration(seconds: 30));
      if (response.statusCode != 204) {
        throw ChatApiException(
          'Impossible de supprimer cette discussion (${response.statusCode}).',
        );
      }
    } on TimeoutException {
      throw ChatApiException('Le serveur met trop de temps à répondre.');
    } on http.ClientException {
      throw ChatApiException('Impossible de joindre le serveur.');
    } finally {
      client.close();
    }
  }

  Future<DashboardMetrics> loadDashboardMetrics() async {
    final client = createHttpClient();
    try {
      final response = await client
          .get(_uri('dashboard/metrics'), headers: _headers())
          .timeout(const Duration(seconds: 30));
      if (response.statusCode != 200) {
        throw ChatApiException(
          _serverErrorMessage(response.statusCode, response.body),
        );
      }
      return DashboardMetrics.fromJson(
        jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>,
      );
    } on TimeoutException {
      throw ChatApiException('Le serveur met trop de temps à répondre.');
    } on http.ClientException {
      throw ChatApiException('Impossible de joindre le serveur.');
    } on FormatException {
      throw ChatApiException('Les métriques reçues sont illisibles.');
    } finally {
      client.close();
    }
  }

  Future<EvaluationReport?> loadLatestEvaluation() async {
    final client = createHttpClient();
    try {
      final response = await client
          .get(_uri('dashboard/evaluation'), headers: _headers())
          .timeout(const Duration(seconds: 30));
      if (response.statusCode != 200) {
        throw ChatApiException(
          _serverErrorMessage(response.statusCode, response.body),
        );
      }
      final data =
          jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
      final report = data['report'];
      return report == null
          ? null
          : EvaluationReport.fromJson(report as Map<String, dynamic>);
    } on TimeoutException {
      throw ChatApiException('Le serveur met trop de temps à répondre.');
    } on http.ClientException {
      throw ChatApiException('Impossible de joindre le serveur.');
    } on FormatException {
      throw ChatApiException('Le rapport d’évaluation est illisible.');
    } finally {
      client.close();
    }
  }

  Future<EvaluationReport> runEvaluation() async {
    final client = createHttpClient();
    try {
      final response = await client
          .post(_uri('dashboard/evaluation/run'), headers: _headers())
          .timeout(const Duration(minutes: 5));
      if (response.statusCode != 200) {
        throw ChatApiException(
          _serverErrorMessage(response.statusCode, response.body),
        );
      }
      return EvaluationReport.fromJson(
        jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>,
      );
    } on TimeoutException {
      throw ChatApiException('L’évaluation prend trop de temps. Réessayez.');
    } on http.ClientException {
      throw ChatApiException('Impossible de joindre le serveur.');
    } on FormatException {
      throw ChatApiException('Le rapport d’évaluation est illisible.');
    } finally {
      client.close();
    }
  }

  /// Version sans streaming (gardée en repli).
  Future<ChatMessage> ask(String question, {String? sessionId}) async {
    final payload = <String, dynamic>{'question': question};
    if (sessionId != null) payload['session_id'] = sessionId;
    try {
      final response = await http
          .post(
            _uri('chat'),
            headers: _headers(json: true),
            body: jsonEncode(payload),
          )
          .timeout(const Duration(seconds: 180));

      if (response.statusCode != 200) {
        throw ChatApiException(
          _serverErrorMessage(response.statusCode, response.body),
        );
      }

      final data =
          jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
      final sources = (data['sources'] as List)
          .map((s) => Source.fromJson(s as Map<String, dynamic>))
          .toList();

      return ChatMessage(
        text: data['answer'] as String,
        isUser: false,
        sources: sources,
      );
    } on TimeoutException {
      throw ChatApiException('Le serveur met trop de temps à répondre.');
    } on http.ClientException {
      throw ChatApiException(
        'Impossible de joindre le serveur. Vérifie que l’API est lancée '
        'et que l’adresse est correcte.',
      );
    } on FormatException {
      throw ChatApiException('Réponse du serveur illisible.');
    }
  }

  /// Version streaming : émet les sources puis les morceaux de texte.
  /// [history] contient les échanges précédents (mémoire de conversation).
  Stream<ChatChunk> askStream(
    String question, {
    Uint8List? imageBytes,
    Uint8List? audioBytes,
    String audioMime = 'audio/wav',
    String? sessionId,
  }) async* {
    final client = createHttpClient();
    try {
      final payload = <String, dynamic>{
        'question': question.isEmpty && imageBytes != null
            ? 'Décris cette image et donne les informations liées dans la brochure EMSI.'
            : question,
      };
      if (sessionId != null) payload['session_id'] = sessionId;
      if (imageBytes != null) {
        payload['image_base64'] = base64Encode(imageBytes);
      }
      if (audioBytes != null) {
        payload['audio_base64'] = base64Encode(audioBytes);
        payload['audio_mime'] = audioMime;
      }

      final request = http.Request('POST', _uri('chat/stream'))
        ..headers.addAll(_headers(json: true))
        ..body = jsonEncode(payload);

      final response = await client
          .send(request)
          .timeout(const Duration(seconds: 180));

      if (response.statusCode != 200) {
        throw ChatApiException(
          _serverErrorMessage(
            response.statusCode,
            await response.stream.bytesToString(),
          ),
        );
      }

      final lines = response.stream
          .transform(utf8.decoder)
          .transform(const LineSplitter())
          // Délai maximal entre deux morceaux (chargement du modèle compris).
          .timeout(const Duration(seconds: 180));

      await for (final line in lines) {
        if (line.trim().isEmpty) continue;
        final event = jsonDecode(line) as Map<String, dynamic>;
        switch (event['type']) {
          case 'sources':
            yield ChatChunk(
              sources: (event['sources'] as List)
                  .map((s) => Source.fromJson(s as Map<String, dynamic>))
                  .toList(),
            );
          case 'token':
            yield ChatChunk(token: event['content'] as String);
          case 'transcript':
            yield ChatChunk(transcript: event['content'] as String);
          case 'error':
            throw ChatApiException(event['message'] as String);
          case 'images':
            yield ChatChunk(
              images: (event['images'] as List)
                  .map((i) => ImageResult.fromJson(i as Map<String, dynamic>))
                  .toList(),
            );
          case 'step':
            yield ChatChunk(
              step: AgentStep(
                tool: event['tool'] as String,
                status: event['status'] as String,
              ),
            );
          case 'done':
            return;
        }
      }
    } on TimeoutException {
      throw ChatApiException('Le serveur met trop de temps à répondre.');
    } on http.ClientException {
      throw ChatApiException(
        'Impossible de joindre le serveur. Vérifie que l’API est lancée '
        'et que l’adresse est correcte.',
      );
    } on FormatException {
      throw ChatApiException('Réponse du serveur illisible.');
    } finally {
      client.close();
    }
  }
}
