import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:smart_app_william/models/chat_models.dart';
import 'package:smart_app_william/screens/chat_page.dart';
import 'package:smart_app_william/services/chat_api.dart';

class FakeChatApi extends ChatApi {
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
