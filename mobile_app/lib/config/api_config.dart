import 'dart:io';

class ApiConfig {
  static const baseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'https://crops-price-forecast.onrender.com',
  );

  static Uri? get serverUri => parseBaseUrl(baseUrl);

  static String get configurationError {
    if (baseUrl.trim().isEmpty) {
      return 'Set API_BASE_URL to your deployed HTTPS URL in '
          'lib/config/api_config.dart, or build with '
          '--dart-define=API_BASE_URL=https://your-deployed-host.';
    }
    return 'API_BASE_URL must be a public HTTPS base URL without a path, '
        'query, credentials, or local address.';
  }

  static Uri? parseBaseUrl(String value) {
    final trimmedValue = value.trim();
    if (trimmedValue.isEmpty) return null;

    final uri = Uri.tryParse(trimmedValue);
    if (uri == null ||
        uri.scheme != 'https' ||
        !uri.hasAuthority ||
        uri.host.isEmpty ||
        uri.userInfo.isNotEmpty ||
        uri.hasQuery ||
        uri.hasFragment ||
        (uri.path.isNotEmpty && uri.path != '/') ||
        _isLocalHost(uri.host)) {
      return null;
    }
    return uri;
  }

  static bool _isLocalHost(String host) {
    final normalizedHost = host.toLowerCase();
    return InternetAddress.tryParse(normalizedHost) != null ||
        normalizedHost == 'localhost' ||
        normalizedHost.endsWith('.local') ||
        normalizedHost.endsWith('.internal');
  }
}
