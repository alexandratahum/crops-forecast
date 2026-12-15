import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:webview_flutter/webview_flutter.dart';

import 'config/api_config.dart';

const _forest = Color(0xFF14532D);
const _leaf = Color(0xFF2E7D32);
const _cream = Color(0xFFFFFDF5);
const _gold = Color(0xFFF9A825);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const CropAdvisoryApp());
}

class CropAdvisoryApp extends StatelessWidget {
  const CropAdvisoryApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Crop Advisory',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: _forest,
          primary: _forest,
          secondary: _gold,
          surface: _cream,
        ),
        scaffoldBackgroundColor: _cream,
        appBarTheme: const AppBarTheme(
          backgroundColor: _forest,
          foregroundColor: Colors.white,
          centerTitle: false,
        ),
        useMaterial3: true,
      ),
      home: const DashboardPage(),
    );
  }
}

class DashboardPage extends StatefulWidget {
  const DashboardPage({super.key});

  @override
  State<DashboardPage> createState() => _DashboardPageState();
}

class _DashboardPageState extends State<DashboardPage> {
  final Connectivity _connectivity = Connectivity();
  final http.Client _httpClient = http.Client();
  late final WebViewController _webViewController;
  StreamSubscription<List<ConnectivityResult>>? _connectivitySubscription;
  Timer? _retryTimer;

  String? _errorMessage;
  bool _loading = true;
  bool _checkingBackend = false;
  bool _dashboardLoaded = false;
  bool _canGoBack = false;
  int _progress = 0;

  Uri? get _serverUri => ApiConfig.serverUri;

  @override
  void initState() {
    super.initState();
    _webViewController = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(_cream)
      ..setNavigationDelegate(
        NavigationDelegate(
          onProgress: (progress) {
            if (mounted) setState(() => _progress = progress);
          },
          onPageStarted: (_) {
            if (mounted) {
              setState(() {
                _loading = true;
                _errorMessage = null;
              });
            }
          },
          onPageFinished: (_) async {
            if (!mounted) return;
            final canGoBack = await _webViewController.canGoBack();
            if (mounted) {
              setState(() {
                _loading = false;
                _dashboardLoaded = true;
                _errorMessage = null;
                _canGoBack = canGoBack;
              });
            }
          },
          onWebResourceError: (error) {
            if ((error.isForMainFrame ?? true) && mounted) {
              setState(() {
                _loading = false;
                _errorMessage =
                    'The Crop Advisory service could not load. Check your internet connection and retry.';
              });
            }
          },
          onNavigationRequest: (request) {
            final target = Uri.tryParse(request.url);
            final serverUri = _serverUri;
            if (target != null &&
                serverUri != null &&
                target.scheme == serverUri.scheme &&
                target.host == serverUri.host &&
                target.port == serverUri.port) {
              return NavigationDecision.navigate;
            }
            if (mounted) {
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(
                  content: Text('External pages are blocked in this app.'),
                ),
              );
            }
            return NavigationDecision.prevent;
          },
        ),
      );

    _connectivitySubscription = _connectivity.onConnectivityChanged.listen(
      _onConnectivityChanged,
    );
    _retryTimer = Timer.periodic(const Duration(seconds: 15), (_) {
      if (_errorMessage != null && _serverUri != null) {
        _checkBackend();
      }
    });
    _checkBackend();
  }

  bool _isConnected(List<ConnectivityResult> results) =>
      results.any((result) => result != ConnectivityResult.none);

  Future<void> _onConnectivityChanged(List<ConnectivityResult> results) async {
    if (!_isConnected(results)) {
      if (mounted) {
        setState(() {
          _loading = false;
          _errorMessage =
              'No internet connection. Connect to Wi-Fi or mobile data to load the dashboard.';
        });
      }
      return;
    }
    await _checkBackend();
  }

  Future<void> _checkBackend() async {
    if (!mounted || _checkingBackend) return;
    final serverUri = _serverUri;
    if (serverUri == null) {
      setState(() {
        _loading = false;
        _errorMessage = ApiConfig.configurationError;
      });
      return;
    }

    _checkingBackend = true;
    setState(() {
      _loading = true;
      _errorMessage = null;
    });
    try {
      final connectivity = await _connectivity.checkConnectivity();
      if (!_isConnected(connectivity)) {
        _setError(
          'No internet connection. Connect to Wi-Fi or mobile data to load the dashboard.',
        );
        return;
      }

      final response = await _httpClient
          .get(serverUri.resolve('/healthz'))
          .timeout(const Duration(seconds: 90));
      if (response.statusCode != 200) {
        _setError(
          'The Crop Advisory backend returned HTTP ${response.statusCode}. Please retry in a moment.',
        );
        return;
      }
      if (!_isHealthyResponse(response)) {
        _setError(
          'The Crop Advisory backend returned an invalid health-check response. Please retry.',
        );
        return;
      }

      await _webViewController.loadRequest(serverUri.replace(path: '/'));
    } on SocketException {
      _setError(await _connectionErrorMessage());
    } on HandshakeException {
      _setError(
        'The secure connection to the Crop Advisory service failed. Please retry.',
      );
    } on TimeoutException {
      _setError(await _connectionErrorMessage());
    } on http.ClientException {
      _setError(await _connectionErrorMessage());
    } on PlatformException {
      _setError(
        'The Crop Advisory dashboard could not be opened. Please retry.',
      );
    } finally {
      _checkingBackend = false;
      if (mounted) setState(() {});
    }
  }

  bool _isHealthyResponse(http.Response response) {
    try {
      final body = jsonDecode(response.body);
      return body is Map<String, dynamic> && body['status'] == 'ok';
    } on FormatException {
      return false;
    }
  }

  Future<String> _connectionErrorMessage() async {
    try {
      final connectivity = await _connectivity.checkConnectivity();
      if (!_isConnected(connectivity)) {
        return 'No internet connection. Connect to Wi-Fi or mobile data to load the dashboard.';
      }
    } on PlatformException {
      return 'Could not verify the internet connection. Please retry.';
    }
    return 'The Crop Advisory backend is unavailable. Check your connection and retry.';
  }

  void _setError(String message) {
    if (!mounted) return;
    setState(() {
      _loading = false;
      _errorMessage = message;
    });
  }

  Future<void> _goBack() async {
    if (await _webViewController.canGoBack()) {
      await _webViewController.goBack();
    }
  }

  @override
  void dispose() {
    _retryTimer?.cancel();
    _connectivitySubscription?.cancel();
    _httpClient.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final hasUrl = _serverUri != null;
    return PopScope(
      canPop: !_canGoBack,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && _canGoBack) _goBack();
      },
      child: Scaffold(
        appBar: AppBar(
          leading: _canGoBack
              ? IconButton(
                  tooltip: 'Back',
                  onPressed: _goBack,
                  icon: const Icon(Icons.arrow_back),
                )
              : null,
          title: const Row(
            children: [
              SizedBox(
                width: 36,
                height: 36,
                child: CustomPaint(painter: CropAdvisoryLogoPainter()),
              ),
              SizedBox(width: 8),
              Text('Crop Advisory'),
            ],
          ),
          actions: [
            if (hasUrl)
              IconButton(
                tooltip: 'Refresh',
                onPressed: _checkBackend,
                icon: const Icon(Icons.refresh),
              ),
          ],
        ),
        body: Column(
          children: [
            if (_loading)
              LinearProgressIndicator(
                value: _progress == 0 ? null : _progress / 100,
                color: _gold,
                backgroundColor: const Color(0xFFE8F5E9),
              ),
            if (_errorMessage != null)
              Expanded(
                child: _buildErrorState(_errorMessage!, canRetry: hasUrl),
              )
            else if (_dashboardLoaded || _loading)
              Expanded(
                child: _loading && !_dashboardLoaded
                    ? const Center(
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            CircularProgressIndicator(color: _leaf),
                            SizedBox(height: 16),
                            Text('Loading Crop Advisory Dashboard...'),
                          ],
                        ),
                      )
                    : WebViewWidget(controller: _webViewController),
              ),
          ],
        ),
      ),
    );
  }

  Widget _buildErrorState(String message, {required bool canRetry}) {
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 440),
          child: Card(
            color: Colors.white,
            elevation: 3,
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.cloud_off, size: 48, color: _leaf),
                  const SizedBox(height: 16),
                  Text(
                    message,
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.bodyLarge,
                  ),
                  if (canRetry) ...[
                    const SizedBox(height: 20),
                    FilledButton.icon(
                      onPressed: _checkingBackend ? null : _checkBackend,
                      icon: const Icon(Icons.refresh),
                      label: const Text('Retry'),
                      style: FilledButton.styleFrom(
                        backgroundColor: _leaf,
                        minimumSize: const Size.fromHeight(48),
                      ),
                    ),
                    const SizedBox(height: 8),
                    const Text(
                      'The app will also retry automatically when a connection is available.',
                      textAlign: TextAlign.center,
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class CropAdvisoryLogoPainter extends CustomPainter {
  const CropAdvisoryLogoPainter();

  @override
  void paint(Canvas canvas, Size size) {
    final scale = size.width / 96;
    canvas.save();
    canvas.scale(scale);

    final background = Paint()..color = _forest;
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        const Rect.fromLTWH(0, 0, 96, 96),
        const Radius.circular(20),
      ),
      background,
    );

    final leaf = Path()
      ..moveTo(12, 72)
      ..cubicTo(12, 48, 26, 23, 58, 13)
      ..cubicTo(62, 43, 50, 65, 19, 75)
      ..cubicTo(19, 75, 28, 54, 48, 34)
      ..cubicTo(32, 44, 21, 59, 12, 72)
      ..close();
    canvas.drawPath(leaf, Paint()..color = _cream);

    final goldStroke = Paint()
      ..color = _gold
      ..strokeWidth = 4
      ..strokeCap = StrokeCap.round
      ..style = PaintingStyle.stroke;
    final stem = Path()
      ..moveTo(18, 72)
      ..cubicTo(28, 57, 42, 42, 57, 28);
    canvas.drawPath(stem, goldStroke);

    final bars = Paint()..color = _gold;
    canvas.drawRect(const Rect.fromLTWH(58, 62, 8, 10), bars);
    canvas.drawRect(const Rect.fromLTWH(70, 49, 8, 23), bars);
    canvas.drawRect(const Rect.fromLTWH(82, 34, 8, 38), bars);
    canvas.drawLine(
      const Offset(55, 75),
      const Offset(89, 75),
      Paint()
        ..color = _cream
        ..strokeWidth = 3
        ..strokeCap = StrokeCap.round,
    );

    canvas.restore();
  }

  @override
  bool shouldRepaint(CropAdvisoryLogoPainter oldDelegate) => false;
}
