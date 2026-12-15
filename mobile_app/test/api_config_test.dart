import 'package:crop_advisory/config/api_config.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('uses the deployed Crop Advisory backend by default', () {
    expect(
      ApiConfig.serverUri,
      Uri.parse('https://crops-price-forecast.onrender.com'),
    );
  });

  group('ApiConfig.parseBaseUrl', () {
    test('accepts a public HTTPS origin', () {
      expect(
        ApiConfig.parseBaseUrl('https://forecast.example.test'),
        Uri.parse('https://forecast.example.test'),
      );
    });

    test('accepts an HTTPS origin with a trailing slash', () {
      expect(
        ApiConfig.parseBaseUrl('https://forecast.example.test/'),
        Uri.parse('https://forecast.example.test/'),
      );
    });

    test('rejects missing, non-HTTPS, local, and path-based URLs', () {
      for (final value in [
        '',
        '<YOUR_BACKEND_URL>',
        'http://forecast.example.test',
        'https://localhost:5000',
        'https://192.168.1.20:5000',
        'https://forecast.example.test/dashboard',
        'https://user:password@forecast.example.test',
        'https://forecast.example.test?debug=true',
      ]) {
        expect(ApiConfig.parseBaseUrl(value), isNull, reason: value);
      }
    });
  });
}
