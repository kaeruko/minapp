import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:minapp_mobile/girls/api.dart';
import 'package:minapp_mobile/girls/girls_shop_api.dart';
import 'package:minapp_mobile/girls/girls_shop_page.dart';
import 'package:minapp_mobile/girls/hosted_girls_api.dart';
import 'package:minapp_mobile/app_webview.dart';
import 'package:minapp_mobile/girls/girls_scaffold.dart';
import 'package:minapp_mobile/hosted_app_webview.dart';
import 'package:minapp_mobile/hosted_authoring_bridge.dart';
import 'package:minapp_mobile/hosted_authoring_launch_client.dart';
import 'package:minapp_mobile/hosted_runtime_bridge.dart';
import 'package:webview_flutter/webview_flutter.dart' show WebViewWidget;
import 'package:webview_flutter_android/webview_flutter_android.dart';
import 'package:webview_flutter_platform_interface/webview_flutter_platform_interface.dart';

const String _contentToken = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA';
const String _otherContentToken = 'CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC';
const String _runtimeToken = 'BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB';
const String _origin = 'https://apps.example.com';

const String appId = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
const String groupId = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb';
const String ownerUserId = 'cccccccccccccccccccccccccccccccc';

http.Response jsonResponse(Object value, [int status = 200]) => http.Response(
      jsonEncode(value),
      status,
      headers: const <String, String>{'content-type': 'application/json'},
    );

void main() {
  late _FakeWebViewPlatform platform;
  late _FakeRuntimeTransport transport;

  setUp(() {
    platform = _FakeWebViewPlatform();
    transport = _FakeRuntimeTransport();
    WebViewPlatform.instance = platform;
  });

  Future<void> openSession(
    WidgetTester tester,
    String path, {
    String runtimeToken = _runtimeToken,
    bool settle = true,
    bool embedded = false,
  }) async {
    final Widget page = HostedAppWebViewPage.session(
      title: 'うたってみよう',
      contentUri: Uri.parse('$_origin$path'),
      runtimeToken: runtimeToken,
      runtimeTransport: transport,
    );
    await tester.pumpWidget(
      MaterialApp(
        home: embedded ? GirlsScaffoldChromeScope(child: page) : page,
      ),
    );
    if (settle) {
      await tester.pumpAndSettle();
    } else {
      await tester.pump();
    }
  }

  for (final bool embedded in <bool>[false, true]) {
    testWidgets('Android Hosted app chrome follows Girls embedding: $embedded',
        (WidgetTester tester) async {
      platform.useAndroidController = true;
      await openSession(
        tester,
        '/hosted/content/$_contentToken/index.html',
        embedded: embedded,
      );

      expect(find.byType(AppBar), embedded ? findsNothing : findsOneWidget);
      expect(
        find.byKey(const Key('girls-app-home')),
        embedded ? findsOneWidget : findsNothing,
      );
      expect(find.byType(WebViewWidget), findsOneWidget);
      final _FakeAndroidWebViewController controller =
          platform.controller! as _FakeAndroidWebViewController;
      expect(
        controller.insetCalls,
        embedded
            ? <List<AndroidWebViewInsets>>[
                <AndroidWebViewInsets>[
                  AndroidWebViewInsets.statusBars,
                  AndroidWebViewInsets.displayCutout,
                ],
              ]
            : isEmpty,
      );
      expect(tester.takeException(), isNull);
    });

    if (embedded) {
      testWidgets('Girls hosted home button invokes the shared home action',
          (WidgetTester tester) async {
        int homeCalls = 0;
        await tester.pumpWidget(MaterialApp(
          home: GirlsScaffoldChromeScope(
            onHome: () => homeCalls++,
            child: HostedAppWebViewPage.session(
              title: 'アプリ',
              contentUri: Uri.parse(
                '$_origin/hosted/content/$_contentToken/index.html',
              ),
              runtimeToken: _runtimeToken,
              runtimeTransport: transport,
            ),
          ),
        ));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('girls-app-home')));
        await tester.pump();
        expect(homeCalls, 1);
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('authoring keeps its title bar with Girls embedding: $embedded',
        (WidgetTester tester) async {
      platform.useAndroidController = true;
      final Widget page = HostedAppWebViewPage.authoring(
        title: '作品を編集',
        launch: HostedAuthoringLaunchGrant(
          contentUri: Uri.parse(
            '$_origin/hosted/authoring-editor/$_contentToken/index.html',
          ),
          contentExpiresIn: 600,
          runtimeToken: _runtimeToken,
          runtimeExpiresIn: 600,
          authoringToken: _otherContentToken,
          authoringExpiresIn: 600,
          contentId: '11111111111111111111111111111111',
          contentFormat: 'example/story@1',
          editorAppId: '22222222222222222222222222222222',
          allowedOperations: const <String>['load', 'save_document'],
        ),
        runtimeTransport: transport,
        authoringTransport: _FakeAuthoringTransport(),
        authoringPreviewHost: (_) async => null,
      );
      await tester.pumpWidget(MaterialApp(
        home: embedded ? GirlsScaffoldChromeScope(child: page) : page,
      ));
      await tester.pumpAndSettle();

      expect(find.byType(AppBar), findsOneWidget);
      expect(find.text('作品を編集'), findsOneWidget);
      expect(find.byType(WebViewWidget), findsOneWidget);
      expect(
        (platform.controller! as _FakeAndroidWebViewController).insetCalls,
        isEmpty,
      );
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('shop play returns and opens existing arrangement without duplicate', (
    WidgetTester tester,
  ) async {
    int addRequests = 0;
    final MockClient client = MockClient((http.Request request) async {
      if (request.method == 'POST' &&
          request.url.path == '/shop/apps/$appId/launch') {
        return jsonResponse(<String, Object?>{
          'url': '$_origin/hosted/content/$_contentToken/index.html',
          'runtime_token': _runtimeToken,
          'expires_in': 600,
        });
      }
      if (request.method == 'GET' &&
          request.url.path == '/hosted/groups/$groupId/apps') {
        return jsonResponse(<String, Object?>{
          'apps': <Object?>[
            <String, Object?>{
              'app_id': 'dddddddddddddddddddddddddddddddd',
              'group_id': groupId,
              'title': 'ねこゲーム',
              'source_kind': 'upload',
              'created_at': '2026-09-30T00:00:00Z',
              'owner_user_id': ownerUserId,
              'editable': true,
              'source_revision': 1,
              'published_version': null,
              'shop_source_app_id': appId,
              'shop_source_version': 1,
            },
          ],
        });
      }
      if (request.method == 'GET' &&
          request.url.path ==
              '/hosted/my/apps/dddddddddddddddddddddddddddddddd') {
        return jsonResponse(<String, Object?>{
          'app_id': 'dddddddddddddddddddddddddddddddd',
          'group_id': groupId,
          'title': 'ねこゲーム',
          'source_kind': 'upload',
          'created_at': '2026-09-30T00:00:00Z',
          'owner_user_id': ownerUserId,
          'editable': true,
          'source_revision': 1,
          'published_version': null,
          'shop_source_app_id': appId,
          'shop_source_version': 1,
          'stats': <String, Object?>{
            'total_plays': 0,
            'unique_users': 0,
            'monthly_plays': 0,
          },
          'visibility': 'visible',
          'group_name': 'テストグループ',
          'source_history': <Object?>[],
          'published_history': <Object?>[],
        });
      }
      if (request.method == 'POST' &&
          request.url.path == '/shop/apps/$appId/add') {
        addRequests += 1;
        return jsonResponse(<String, Object?>{}, 500);
      }
      throw StateError(
        'Unexpected request: ${request.method} ${request.url.path}',
      );
    });
    addTearDown(client.close);
    final HostedGirlsApi api = HostedGirlsApi(
      baseUri: Uri.parse('https://example.com'),
      client: client,
    );
    final GirlsShopApi shopApi = GirlsShopApi(
      baseUri: Uri.parse('https://example.com'),
      client: client,
    );
    addTearDown(shopApi.close);

    await tester.pumpWidget(MaterialApp(
      builder: (BuildContext context, Widget? child) =>
          GirlsScaffoldChromeScope(child: child!),
      home: GirlsShopDetailPage(
        api: api,
        shopApi: shopApi,
        session: const AuthenticatedSession(
          accessToken: 'test-token',
          expiresIn: 3600,
        ),
        app: GirlsShopApp(
          appId: appId,
          version: '1',
          title: 'ねこゲーム',
          ownerUserId: ownerUserId,
          ownerDisplayName: 'ねこさん',
          publishedAt: DateTime.utc(2026, 9, 30),
          sha256: List<String>.filled(64, 'd').join(),
        ),
        currentGroup: const HostedGroup(
          groupId: groupId,
          name: 'テストグループ',
          role: 'owner',
          status: 'active',
        ),
        onHideCreator: (_) async {},
      ),
    ));
    await tester.pumpAndSettle();

    final Finder play = find.widgetWithText(FilledButton, 'あそんでみる');
    final Finder back = find.byKey(const Key('girls-shop-play-back'));
    final Finder arrange = find.byKey(const Key('girls-shop-play-arrange'));
    await tester.tap(play);
    await tester.pumpAndSettle();
    expect(back, findsOneWidget);
    expect(arrange, findsOneWidget);
    expect(find.byKey(const Key('girls-app-home')), findsNothing);
    expect(find.byType(WebViewWidget), findsOneWidget);
    await tester.tap(back);
    await tester.pumpAndSettle();
    expect(play, findsOneWidget);
    expect(addRequests, 0);

    await tester.tap(play);
    await tester.pumpAndSettle();
    await tester.tap(arrange);
    await tester.pumpAndSettle();
    expect(addRequests, 0);
    expect(find.text('どうやってアレンジする？'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Novel authoring replaces the shared Girls footer only while open',
      (WidgetTester tester) async {
    final List<bool> footerHidden = <bool>[];
    final Widget page = HostedAppWebViewPage.authoring(
      title: 'ノベルエディタ',
      launch: HostedAuthoringLaunchGrant(
        contentUri: Uri.parse(
          '$_origin/hosted/authoring-editor/$_contentToken/index.html',
        ),
        contentExpiresIn: 600,
        runtimeToken: _runtimeToken,
        runtimeExpiresIn: 600,
        authoringToken: _otherContentToken,
        authoringExpiresIn: 600,
        contentId: '11111111111111111111111111111111',
        contentFormat: 'minapp/novel@1',
        editorAppId: '22222222222222222222222222222222',
        allowedOperations: const <String>[
          'load',
          'save_document',
          'preview_request',
          'publish_request',
        ],
      ),
      runtimeTransport: transport,
      authoringTransport: _FakeAuthoringTransport(),
      authoringPreviewHost: (_) async => null,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: GirlsScaffoldChromeScope(
          onSharedFooterHiddenChanged: footerHidden.add,
          child: page,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(footerHidden, <bool>[true]);
    expect(tester.takeException(), isNull);

    await tester.pumpWidget(
      const MaterialApp(home: SizedBox.shrink()),
    );
    await tester.pumpAndSettle();

    expect(footerHidden, <bool>[true, false]);
    expect(tester.takeException(), isNull);
  });

  testWidgets('non-Novel authoring leaves the shared Girls footer alone',
      (WidgetTester tester) async {
    final List<bool> footerHidden = <bool>[];
    final Widget page = HostedAppWebViewPage.authoring(
      title: '作品を編集',
      launch: HostedAuthoringLaunchGrant(
        contentUri: Uri.parse(
          '$_origin/hosted/authoring-editor/$_contentToken/index.html',
        ),
        contentExpiresIn: 600,
        runtimeToken: _runtimeToken,
        runtimeExpiresIn: 600,
        authoringToken: _otherContentToken,
        authoringExpiresIn: 600,
        contentId: '11111111111111111111111111111111',
        contentFormat: 'example/story@1',
        editorAppId: '22222222222222222222222222222222',
        allowedOperations: const <String>[
          'load',
          'save_document',
          'preview_request',
          'publish_request',
        ],
      ),
      runtimeTransport: transport,
      authoringTransport: _FakeAuthoringTransport(),
      authoringPreviewHost: (_) async => null,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: GirlsScaffoldChromeScope(
          onSharedFooterHiddenChanged: footerHidden.add,
          child: page,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(footerHidden, isEmpty);
    expect(tester.takeException(), isNull);
  });

  for (final String operation in <String>[
    'javascript',
    'bridge',
    'navigation',
  ]) {
    testWidgets('Hosted content waits for $operation registration',
        (WidgetTester tester) async {
      final Completer<void> registration = Completer<void>();
      platform.pendingSetup[operation] = registration.future;
      const String path = '/hosted/content/$_contentToken/index.html';

      await openSession(tester, path, settle: false);

      final _FakeWebViewController controller = platform.controller!;
      expect(controller.requests, isEmpty);
      expect(find.byType(WebViewWidget), findsNothing);

      registration.complete();
      await tester.pumpAndSettle();

      expect(controller.requests.single.uri, Uri.parse('$_origin$path'));
      expect(controller.channels, contains('MinAppNativeBridge'));
      expect(controller.navigation, isNotNull);
      expect(controller.localStorageClears, 1);
      expect(controller.cacheClears, 1);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('guest shop preview uses the same WebView session', (
    WidgetTester tester,
  ) async {
    const String appId = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
    const String preview = '/shop/apps/$appId/preview/3/index.html';
    await openSession(tester, preview);
    expect(platform.controller!.requests.single.uri, Uri.parse('$_origin$preview'));
    expect(find.byType(WebViewWidget), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('failed bridge registration stops before loading child content',
      (WidgetTester tester) async {
    final Completer<void> registration = Completer<void>();
    platform.pendingSetup['bridge'] = registration.future;
    await openSession(
      tester,
      '/hosted/content/$_contentToken/index.html',
      settle: false,
    );

    registration.completeError(StateError('bridge unavailable'));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isStateError);
    expect(platform.controller!.requests, isEmpty);
    expect(find.byType(WebViewWidget), findsNothing);
    expect(find.textContaining('bridge unavailable'), findsOneWidget);
  });

  testWidgets('school content waits for navigation policy registration',
      (WidgetTester tester) async {
    final Completer<void> registration = Completer<void>();
    platform.pendingSetup['navigation'] = registration.future;
    final Uri launchUri =
        Uri.parse('$_origin/launch/$_contentToken/index.html');
    await tester.pumpWidget(MaterialApp(
      home: AppWebViewPage(title: '教室の作品', launchUrl: launchUri),
    ));
    await tester.pump();

    final _FakeWebViewController controller = platform.controller!;
    expect(controller.requests, isEmpty);
    registration.complete();
    await tester.pumpAndSettle();

    expect(controller.requests.single.uri, launchUri);
    expect(controller.navigation, isNotNull);
    expect(controller.localStorageClears, 1);
    expect(controller.cacheClears, 1);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Shop session opens its content and keeps navigation scoped',
      (WidgetTester tester) async {
    const String path = '/shop/content/$_contentToken/index.html';
    await openSession(tester, path);

    expect(tester.takeException(), isNull);
    expect(find.text('うたってみよう'), findsOneWidget);
    expect(find.byType(WebViewWidget), findsOneWidget);
    expect(
        find.byKey(const ValueKey<String>('platform-webview')), findsOneWidget);
    expect(
        platform.controller!.requests.single.uri, Uri.parse('$_origin$path'));
    expect(platform.controller!.javaScriptMode, JavaScriptMode.unrestricted);

    final _FakeNavigationDelegate navigation = platform.controller!.navigation!;
    for (final String url in <String>[
      '$_origin$path',
      '$_origin/shop/content/$_contentToken/lyrics.html',
      '$_origin/shop/content/$_contentToken/index.html#verse',
    ]) {
      expect(
        await navigation.onNavigationRequest!(
          NavigationRequest(url: url, isMainFrame: true),
        ),
        NavigationDecision.navigate,
        reason: url,
      );
    }
    for (final String url in <String>[
      '$_origin/shop/content/$_otherContentToken/index.html',
      '$_origin/hosted/content/$_contentToken/index.html',
      'https://elsewhere.example.com$path',
      'http://apps.example.com$path',
      '$_origin/shop/content/$_contentToken/../other/index.html',
    ]) {
      expect(
        await navigation.onNavigationRequest!(
          NavigationRequest(url: url, isMainFrame: true),
        ),
        NavigationDecision.prevent,
        reason: url,
      );
    }
  });

  testWidgets('Shop content receives a working runtime bridge after loading',
      (WidgetTester tester) async {
    const String path = '/shop/content/$_contentToken/index.html';
    await openSession(tester, path);
    expect(tester.takeException(), isNull);

    final _FakeWebViewController controller = platform.controller!;
    controller.navigation!.onPageFinished!('$_origin$path');
    controller.navigation!.onProgress!(100);
    await tester.pumpAndSettle();

    expect(controller.scripts, hasLength(1));
    expect(controller.scripts.single, contains('minappready'));
    expect(controller.scripts.single, contains('MinAppNativeBridge'));
    expect(controller.scripts.single, isNot(contains(_runtimeToken)));
    expect(find.byType(LinearProgressIndicator), findsNothing);

    controller.channels['MinAppNativeBridge']!.onMessageReceived(
      JavaScriptMessage(
        message: jsonEncode(<String, Object?>{
          'version': 1,
          'id': 'shop-state-1',
          'method': 'state.get',
          'key': 'song',
        }),
      ),
    );
    await tester.pumpAndSettle();

    expect(transport.reads, <String>['$_runtimeToken:song']);
    expect(controller.scripts, hasLength(2));
    expect(controller.scripts.last, contains('__minappBridgeReceive'));
    expect(controller.scripts.last, contains('shop-state-1'));
    expect(controller.scripts.last, contains('sparkle'));
    expect(tester.takeException(), isNull);
  });

  for (final String route in <String>[
    'hosted/content',
    'hosted/preview',
    'hosted/authoring-preview',
  ]) {
    testWidgets('$route sessions still open and receive the runtime bridge',
        (WidgetTester tester) async {
      final String path = '/$route/$_contentToken/index.html';
      await openSession(tester, path);

      expect(tester.takeException(), isNull);
      expect(find.byType(WebViewWidget), findsOneWidget);
      final _FakeWebViewController controller = platform.controller!;
      expect(controller.requests.single.uri, Uri.parse('$_origin$path'));
      controller.navigation!.onPageFinished!('$_origin$path');
      await tester.pumpAndSettle();
      expect(controller.scripts.single, contains('minappready'));
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('outdated shop preview HTTP 409 shows a native error, not JSON',
      (WidgetTester tester) async {
    const String path =
        '/shop/apps/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/preview/2/index.html';
    await openSession(tester, path);
    final _FakeWebViewController controller = platform.controller!;
    final Uri uri = Uri.parse('$_origin$path');
    controller.navigation!.onHttpError!(HttpResponseError(
      request: WebResourceRequest(uri: uri),
      response: WebResourceResponse(uri: uri, statusCode: 409),
    ));
    await tester.pumpAndSettle();

    expect(find.textContaining('ショップの一覧を更新して'), findsOneWidget);
    expect(find.byType(WebViewWidget), findsNothing);
    expect(tester.takeException(), isA<StateError>());
  });

  testWidgets('shop subresource HTTP error does not stop the app page',
      (WidgetTester tester) async {
    const String path =
        '/shop/apps/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/preview/2/index.html';
    await openSession(tester, path);
    final _FakeWebViewController controller = platform.controller!;
    final Uri asset = Uri.parse(
        '$_origin/shop/apps/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/preview/2/app.js');
    controller.navigation!.onHttpError!(HttpResponseError(
      request: WebResourceRequest(uri: asset),
      response: WebResourceResponse(uri: asset, statusCode: 404),
    ));
    await tester.pumpAndSettle();

    expect(find.byType(WebViewWidget), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('invalid content URL shows an error instead of an error widget',
      (WidgetTester tester) async {
    await openSession(tester, '/shop/content/invalid/index.html');

    expect(tester.takeException(), isArgumentError);
    expect(find.text('うたってみよう'), findsOneWidget);
    expect(find.textContaining(RegExp(r'作品.*(開けません|停止)')), findsOneWidget);
    expect(find.byType(ErrorWidget), findsNothing);
    expect(find.byType(WebViewWidget), findsNothing);
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(platform.controller, isNull);
  });

  testWidgets('invalid runtime token shows an error before loading content',
      (WidgetTester tester) async {
    await openSession(
      tester,
      '/hosted/content/$_contentToken/index.html',
      runtimeToken: 'invalid',
    );

    expect(tester.takeException(), isArgumentError);
    expect(find.textContaining(RegExp(r'作品.*(開けません|停止)')), findsOneWidget);
    expect(find.byType(ErrorWidget), findsNothing);
    expect(find.byType(WebViewWidget), findsNothing);
    expect(platform.controller, isNull);
  });
}

class _FakeRuntimeTransport extends Fake implements HostedRuntimeTransport {
  final List<String> reads = <String>[];

  @override
  Future<Object?> getState(String runtimeToken, String key) async {
    reads.add('$runtimeToken:$key');
    return 'sparkle';
  }
}

class _FakeAuthoringTransport extends Fake implements HostedAuthoringTransport {}

class _FakeWebViewPlatform extends WebViewPlatform {
  _FakeWebViewController? controller;
  bool useAndroidController = false;
  final Map<String, Future<void>> pendingSetup = <String, Future<void>>{};

  @override
  PlatformWebViewCookieManager createPlatformCookieManager(
    PlatformWebViewCookieManagerCreationParams params,
  ) =>
      _FakeCookieManager(params);

  @override
  PlatformWebViewController createPlatformWebViewController(
    PlatformWebViewControllerCreationParams params,
  ) {
    return controller = useAndroidController
        ? _FakeAndroidWebViewController(params, pendingSetup)
        : _FakeWebViewController(params, pendingSetup);
  }

  @override
  PlatformNavigationDelegate createPlatformNavigationDelegate(
    PlatformNavigationDelegateCreationParams params,
  ) =>
      _FakeNavigationDelegate(params);

  @override
  PlatformWebViewWidget createPlatformWebViewWidget(
    PlatformWebViewWidgetCreationParams params,
  ) =>
      _FakeWebViewWidget(params);
}

class _FakeCookieManager extends PlatformWebViewCookieManager {
  _FakeCookieManager(super.params) : super.implementation();

  @override
  Future<bool> clearCookies() async => true;
}

class _FakeWebViewWidget extends PlatformWebViewWidget {
  _FakeWebViewWidget(super.params) : super.implementation();

  @override
  Widget build(BuildContext context) {
    return const SizedBox(key: ValueKey<String>('platform-webview'));
  }
}

class _FakeWebViewController extends PlatformWebViewController {
  _FakeWebViewController(super.params, this.pendingSetup)
      : super.implementation();

  final Map<String, Future<void>> pendingSetup;
  final List<LoadRequestParams> requests = <LoadRequestParams>[];
  final List<String> scripts = <String>[];
  final Map<String, JavaScriptChannelParams> channels =
      <String, JavaScriptChannelParams>{};
  _FakeNavigationDelegate? navigation;
  JavaScriptMode? javaScriptMode;
  Color? backgroundColor;
  int localStorageClears = 0;
  int cacheClears = 0;

  @override
  Future<void> setBackgroundColor(Color color) async {
    backgroundColor = color;
  }

  @override
  Future<void> clearCache() async {
    cacheClears += 1;
  }

  @override
  Future<void> clearLocalStorage() async {
    localStorageClears += 1;
  }

  @override
  Future<void> setJavaScriptMode(JavaScriptMode mode) async {
    await pendingSetup['javascript'];
    javaScriptMode = mode;
  }

  @override
  Future<void> setOnPlatformPermissionRequest(
    void Function(PlatformWebViewPermissionRequest request) onPermissionRequest,
  ) async {}

  @override
  Future<void> setPlatformNavigationDelegate(
    PlatformNavigationDelegate handler,
  ) async {
    await pendingSetup['navigation'];
    navigation = handler as _FakeNavigationDelegate;
  }

  @override
  Future<void> addJavaScriptChannel(JavaScriptChannelParams channel) async {
    await pendingSetup['bridge'];
    channels[channel.name] = channel;
  }

  @override
  Future<void> loadRequest(LoadRequestParams params) async {
    requests.add(params);
  }

  @override
  Future<void> runJavaScript(String javaScript) async {
    scripts.add(javaScript);
  }
}

class _FakeAndroidWebViewController extends _FakeWebViewController
    implements AndroidWebViewController {
  _FakeAndroidWebViewController(super.params, super.pendingSetup);

  final List<List<AndroidWebViewInsets>> insetCalls =
      <List<AndroidWebViewInsets>>[];

  @override
  Future<void> setInsetsForWebContentToIgnore(
    List<AndroidWebViewInsets> insets,
  ) async {
    expect(requests, isEmpty);
    insetCalls.add(insets);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _FakeNavigationDelegate extends PlatformNavigationDelegate {
  _FakeNavigationDelegate(super.params) : super.implementation();

  NavigationRequestCallback? onNavigationRequest;
  PageEventCallback? onPageFinished;
  ProgressCallback? onProgress;
  HttpResponseErrorCallback? onHttpError;

  @override
  Future<void> setOnNavigationRequest(
      NavigationRequestCallback callback) async {
    onNavigationRequest = callback;
  }

  @override
  Future<void> setOnPageFinished(PageEventCallback callback) async {
    onPageFinished = callback;
  }

  @override
  Future<void> setOnProgress(ProgressCallback callback) async {
    onProgress = callback;
  }

  @override
  Future<void> setOnHttpError(HttpResponseErrorCallback callback) async {
    onHttpError = callback;
  }
}
