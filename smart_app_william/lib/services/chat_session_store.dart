import 'package:shared_preferences/shared_preferences.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';

class ChatSessionException implements Exception {
  const ChatSessionException(this.message);

  final String message;

  @override
  String toString() => message;
}

class ChatSessionStore {
  const ChatSessionStore();

  static const _keyPrefix = 'emsi.chat.session.';
  static final _uuid = Uuid();
  static final _uuidPattern = RegExp(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
    caseSensitive: false,
  );

  Future<String> getOrCreateForCurrentUser() {
    final userId = Supabase.instance.client.auth.currentUser?.id;
    if (userId == null) {
      throw const ChatSessionException(
        'Votre session a expiré. Reconnectez-vous pour continuer.',
      );
    }
    return getOrCreateForUser(userId);
  }

  Future<String> getOrCreateForUser(String userId) async {
    final key = _keyFor(userId);
    final preferences = await SharedPreferences.getInstance();
    final storedId = preferences.getString(key);
    if (storedId != null && _uuidPattern.hasMatch(storedId)) {
      return storedId;
    }
    return _saveNewSession(preferences, key);
  }

  Future<String> createNewForCurrentUser() {
    final userId = Supabase.instance.client.auth.currentUser?.id;
    if (userId == null) {
      throw const ChatSessionException(
        'Votre session a expiré. Reconnectez-vous pour continuer.',
      );
    }
    return createNewForUser(userId);
  }

  Future<String> createNewForUser(String userId) async {
    final key = _keyFor(userId);
    final preferences = await SharedPreferences.getInstance();
    return _saveNewSession(preferences, key);
  }

  String _keyFor(String userId) {
    if (userId.trim().isEmpty) {
      throw const ChatSessionException(
        'Impossible de créer une session sans identifiant utilisateur.',
      );
    }
    return '$_keyPrefix$userId';
  }

  Future<String> _saveNewSession(
    SharedPreferences preferences,
    String key,
  ) async {
    final sessionId = _uuid.v4();
    final saved = await preferences.setString(key, sessionId);
    if (!saved) {
      throw const ChatSessionException(
        'Impossible d’enregistrer la session de conversation sur cet appareil.',
      );
    }
    return sessionId;
  }
}
