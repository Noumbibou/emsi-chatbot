import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:smart_app_william/services/chat_session_store.dart';

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  test(
    'reuses a persisted UUID per user and rotates it for a new chat',
    () async {
      const store = ChatSessionStore();

      final firstSession = await store.getOrCreateForUser('user-1');
      final reusedSession = await store.getOrCreateForUser('user-1');
      final otherUserSession = await store.getOrCreateForUser('user-2');
      final newSession = await store.createNewForUser('user-1');

      expect(
        firstSession,
        matches(
          RegExp(
            r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
            caseSensitive: false,
          ),
        ),
      );
      expect(reusedSession, firstSession);
      expect(otherUserSession, isNot(firstSession));
      expect(newSession, isNot(firstSession));
      expect(await store.getOrCreateForUser('user-1'), newSession);
    },
  );
}
