import 'package:flutter/foundation.dart';

class ApiConfig {
  /// Adresse de l'API, modifiable au lancement :
  /// flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8000
  static const String _configuredBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
  );

  static String get baseUrl {
    if (_configuredBaseUrl.isNotEmpty) {
      return _configuredBaseUrl;
    }
    if (kIsWeb) {
      return 'http://127.0.0.1:8000';
    }
    return 'http://10.0.2.2:8000';
  }
}