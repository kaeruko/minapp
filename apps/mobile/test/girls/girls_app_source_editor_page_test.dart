import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:minapp_mobile/girls/api.dart';
import 'package:minapp_mobile/girls/girls_app_management_api.dart';
import 'package:minapp_mobile/girls/girls_app_source_editor_page.dart';
import 'package:minapp_mobile/girls/girls_community.dart';
import 'package:minapp_mobile/girls/girls_home_shop_shell.dart';
import 'package:minapp_mobile/girls/girls_scaffold.dart';
import 'package:minapp_mobile/girls/girls_source_zip.dart';
import 'package:minapp_mobile/girls/hosted_girls_api.dart';

const String _groupId = '0123456789abcdef0123456789abcdef';
const String _appId = 'abcdef0123456789abcdef0123456789';

void main() {
  testWidgets(
    'source editor shows a Home shortcut and confirms unsaved changes',
    (WidgetTester tester) async {
      final GirlsSourceArchive archive = GirlsSourceArchive.fromEntries(
        <String, Uint8List>{
          'index.html': Uint8List.fromList(
            utf8.encode('<html>original</html>'),
          ),
        },
      );
      final GirlsAppManagementApi api = GirlsAppManagementApi(
        baseUri: Uri.parse('https://example.com'),
        client: MockClient((http.Request request) async {
          expect(request.method, 'GET');
          expect(
            request.url.path,
            '/hosted/groups/$_groupId/apps/$_appId/source',
          );
          return http.Response.bytes(
            archive.encode(),
            200,
            headers: <String, String>{
              'content-type': 'application/zip',
              'x-minapp-source-revision': '1',
              'x-minapp-source-sha256': '0' * 64,
            },
          );
        }),
      );
      addTearDown(api.close);
      bool wentHome = false;

      await tester.pumpWidget(
        MaterialApp(
          home: GirlsScaffoldChromeScope(
            onHome: () => wentHome = true,
            child: GirlsAppSourceEditorPage(
              api: api,
              accessToken: 'test-token',
              groupId: _groupId,
              appId: _appId,
              title: 'うさぎのおやつやさん',
              expectedRevision: 1,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final Finder home = find.byKey(
        const Key('girls-source-editor-home'),
      );
      expect(home, findsOneWidget);
      final IconButton homeButton = tester.widget<IconButton>(home);
      expect(homeButton.tooltip, 'ホーム');
      expect(homeButton.icon, isA<Icon>());
      expect((homeButton.icon as Icon).icon, Icons.home_rounded);

      final Finder code = find.byKey(
        const Key('girls-source-editor-code'),
      );
      await tester.enterText(code, '<html>changed</html>');
      await tester.pump();

      await tester.tap(home);
      await tester.pumpAndSettle();
      expect(
        find.byKey(const Key('girls-source-editor-home-confirm-dialog')),
        findsOneWidget,
      );
      expect(find.text('まだ保存していない変更は消えます。'), findsOneWidget);
      expect(wentHome, isFalse);

      await tester.tap(
        find.byKey(const Key('girls-source-editor-home-cancel')),
      );
      await tester.pumpAndSettle();
      expect(wentHome, isFalse);

      await tester.tap(home);
      await tester.pumpAndSettle();
      await tester.tap(
        find.byKey(const Key('girls-source-editor-home-confirm')),
      );
      await tester.pumpAndSettle();
      expect(wentHome, isTrue);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('source editor adds a new code file from the plus menu',
      (WidgetTester tester) async {
    final GirlsSourceArchive archive = GirlsSourceArchive.fromEntries(
      <String, Uint8List>{
        'index.html': Uint8List.fromList(utf8.encode('<html>original</html>')),
      },
    );
    final GirlsAppManagementApi api = GirlsAppManagementApi(
      baseUri: Uri.parse('https://example.com'),
      client: MockClient((http.Request request) async {
        expect(request.method, 'GET');
        expect(
          request.url.path,
          '/hosted/groups/$_groupId/apps/$_appId/source',
        );
        return http.Response.bytes(
          archive.encode(),
          200,
          headers: <String, String>{
            'content-type': 'application/zip',
            'x-minapp-source-revision': '1',
            'x-minapp-source-sha256': '0' * 64,
          },
        );
      }),
    );
    addTearDown(api.close);

    await tester.pumpWidget(
      MaterialApp(
        home: GirlsAppSourceEditorPage(
          api: api,
          accessToken: 'test-token',
          groupId: _groupId,
          appId: _appId,
          title: 'わたしのアプリ',
          expectedRevision: 1,
        ),
      ),
    );
    await tester.pumpAndSettle();

    final Finder addFile = find.byKey(
      const Key('girls-source-editor-add-file'),
    );
    expect(addFile, findsOneWidget);
    await tester.tap(addFile);
    await tester.pumpAndSettle();

    await tester.tap(
      find.byKey(const Key('girls-source-editor-add-code-file')),
    );
    await tester.pumpAndSettle();
    expect(
      find.byKey(const Key('girls-source-editor-add-code-dialog')),
      findsOneWidget,
    );

    await tester.enterText(
      find.byKey(const Key('girls-source-editor-add-code-path')),
      'scripts/app.js',
    );
    await tester.tap(
      find.byKey(const Key('girls-source-editor-add-code-confirm')),
    );
    await tester.pumpAndSettle();

    expect(find.text('scripts/app.js'), findsOneWidget);
    expect(
      tester
          .widget<IconButton>(
            find.byKey(const Key('girls-source-editor-save-appbar')),
          )
          .onPressed,
      isNotNull,
    );
    expect(
      tester
          .widget<TextField>(
            find.byKey(const Key('girls-source-editor-code')),
          )
          .controller!
          .text,
      '',
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('saving keeps editor open and supports another save',
      (WidgetTester tester) async {
    final GirlsSourceArchive archive = GirlsSourceArchive.fromEntries(
      <String, Uint8List>{
        'index.html': Uint8List.fromList(utf8.encode('<html>original</html>')),
      },
    );
    final List<int> updateRevisions = <int>[];
    final List<int> savedCallbacks = <int>[];
    final GirlsAppManagementApi api = GirlsAppManagementApi(
      baseUri: Uri.parse('https://example.com'),
      client: MockClient((http.Request request) async {
        if (request.method == 'GET') {
          return http.Response.bytes(
            archive.encode(),
            200,
            headers: <String, String>{
              'content-type': 'application/zip',
              'x-minapp-source-revision': '1',
              'x-minapp-source-sha256': '0' * 64,
            },
          );
        }
        if (request.method == 'POST') {
          final int expectedRevision = int.parse(
            request.url.queryParameters['revision']!,
          );
          updateRevisions.add(expectedRevision);
          return http.Response(
            jsonEncode(<String, Object?>{
              'revision': expectedRevision + 1,
            }),
            200,
            headers: const <String, String>{
              'content-type': 'application/json',
            },
          );
        }
        fail('Unexpected request: ${request.method} ${request.url}');
      }),
    );
    addTearDown(api.close);

    await tester.pumpWidget(
      MaterialApp(
        home: GirlsAppSourceEditorPage(
          api: api,
          accessToken: 'test-token',
          groupId: _groupId,
          appId: _appId,
          title: 'わたしのアプリ',
          expectedRevision: 1,
          onSaved: (int revision) async {
            savedCallbacks.add(revision);
          },
        ),
      ),
    );
    await tester.pumpAndSettle();

    final Finder code = find.byKey(const Key('girls-source-editor-code'));
    final Finder save = find.byKey(const Key('girls-source-editor-save'));

    await tester.enterText(code, '<html>first</html>');
    await tester.pump();
    await tester.tap(save);
    await tester.pumpAndSettle();

    expect(find.byType(GirlsAppSourceEditorPage), findsOneWidget);
    expect(find.text('編集版を保存したよ。引き続き編集できます。'), findsNothing);
    expect(updateRevisions, <int>[1]);
    expect(savedCallbacks, <int>[2]);
    expect(tester.widget<FilledButton>(save).onPressed, isNull);

    await tester.enterText(code, '<html>second</html>');
    await tester.pump();
    await tester.tap(save);
    await tester.pumpAndSettle();

    expect(find.byType(GirlsAppSourceEditorPage), findsOneWidget);
    expect(updateRevisions, <int>[1, 2]);
    expect(savedCallbacks, <int>[2, 3]);
    expect(tester.takeException(), isNull);
  });

  testWidgets('successful save offers preview and preserves edit flow',
      (WidgetTester tester) async {
    final GirlsSourceArchive archive = GirlsSourceArchive.fromEntries(
      <String, Uint8List>{
        'index.html': Uint8List.fromList(utf8.encode('<html>original</html>')),
      },
    );
    final List<int> savedRevisions = <int>[];
    int previewCount = 0;
    final GirlsAppManagementApi api = GirlsAppManagementApi(
      baseUri: Uri.parse('https://example.com'),
      client: MockClient((http.Request request) async {
        if (request.method == 'GET') {
          return http.Response.bytes(
            archive.encode(),
            200,
            headers: <String, String>{
              'content-type': 'application/zip',
              'x-minapp-source-revision': '1',
              'x-minapp-source-sha256': '0' * 64,
            },
          );
        }
        if (request.method == 'POST') {
          final int revision =
              int.parse(request.url.queryParameters['revision']!);
          return http.Response(
            jsonEncode(<String, Object?>{'revision': revision + 1}),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        fail('Unexpected request: ${request.method} ${request.url}');
      }),
    );
    addTearDown(api.close);

    await tester.pumpWidget(MaterialApp(
      home: GirlsAppSourceEditorPage(
        api: api,
        accessToken: 'test-token',
        groupId: _groupId,
        appId: _appId,
        title: 'わたしのアプリ',
        expectedRevision: 1,
        onSaved: (int revision) async => savedRevisions.add(revision),
        onPreviewRequested: () async {
          previewCount += 1;
        },
      ),
    ));
    await tester.pumpAndSettle();
    final Finder code = find.byKey(const Key('girls-source-editor-code'));
    final Finder save = find.byKey(const Key('girls-source-editor-save'));

    await tester.enterText(code, '<html>first edit</html>');
    await tester.pump();
    expect(find.byKey(const Key('girls-source-editor-preview-dialog')),
        findsNothing);
    await tester.tap(save);
    await tester.pumpAndSettle();

    expect(savedRevisions, <int>[2]);
    expect(find.byKey(const Key('girls-source-editor-preview-dialog')),
        findsOneWidget);
    expect(find.text('保存できたよ！'), findsOneWidget);
    expect(previewCount, 0);
    await tester.tap(find.byKey(const Key('girls-source-editor-preview-later')));
    await tester.pumpAndSettle();
    expect(previewCount, 0);
    expect(find.byType(GirlsAppSourceEditorPage), findsOneWidget);

    await tester.enterText(code, '<html>second edit</html>');
    await tester.pump();
    await tester.tap(save);
    await tester.pumpAndSettle();
    expect(savedRevisions, <int>[2, 3]);
    await tester.tap(find.byKey(const Key('girls-source-editor-preview-open')));
    await tester.pumpAndSettle();
    expect(previewCount, 1);
    expect(find.byType(GirlsAppSourceEditorPage), findsOneWidget);
    expect(
      tester.widget<TextField>(code).controller!.text,
      '<html>second edit</html>',
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('failed save never offers preview',
      (WidgetTester tester) async {
    final GirlsSourceArchive archive = GirlsSourceArchive.fromEntries(
      <String, Uint8List>{
        'index.html': Uint8List.fromList(utf8.encode('<html>original</html>')),
      },
    );
    int previewCount = 0;
    final GirlsAppManagementApi api = GirlsAppManagementApi(
      baseUri: Uri.parse('https://example.com'),
      client: MockClient((http.Request request) async {
        if (request.method == 'GET') {
          return http.Response.bytes(
            archive.encode(),
            200,
            headers: <String, String>{
              'content-type': 'application/zip',
              'x-minapp-source-revision': '1',
              'x-minapp-source-sha256': '0' * 64,
            },
          );
        }
        if (request.method == 'POST') {
          return http.Response(
            jsonEncode(<String, Object?>{
              'code': 'source_conflict',
              'message': 'source save rejected',
            }),
            409,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }
        fail('Unexpected request: ${request.method} ${request.url}');
      }),
    );
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(
      home: GirlsAppSourceEditorPage(
        api: api,
        accessToken: 'test-token',
        groupId: _groupId,
        appId: _appId,
        title: 'わたしのアプリ',
        expectedRevision: 1,
        onPreviewRequested: () async {
          previewCount += 1;
        },
      ),
    ));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.byKey(const Key('girls-source-editor-code')),
      '<html>unsaved edit</html>',
    );
    await tester.pump();
    await tester.tap(find.byKey(const Key('girls-source-editor-save')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('girls-source-editor-preview-dialog')),
        findsNothing);
    expect(previewCount, 0);
    expect(find.byType(GirlsAppSourceEditorPage), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('source editor inside Girls shell keeps its input connection',
      (WidgetTester tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(411, 823);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetViewInsets);
    final archive = GirlsSourceArchive.fromEntries(<String, Uint8List>{
      'index.html': Uint8List.fromList(utf8.encode('<html>original</html>')),
    });
    final client = MockClient((request) async {
      expect(request.method, 'GET');
      if (request.url.path.endsWith('/source')) {
        return http.Response.bytes(archive.encode(), 200, headers: {
          'content-type': 'application/zip',
          'x-minapp-source-revision': '1',
          'x-minapp-source-sha256': '0' * 64,
        });
      }
      return http.Response(
          request.url.path == '/hosted/groups'
              ? jsonEncode(<String, Object?>{
                  'groups': <Object?>[
                    <String, Object?>{
                      'group_id': girlsCommunityGroupId,
                      'name': girlsCommunityGroupName,
                      'role': 'member',
                      'status': 'active',
                    },
                  ],
                })
              : '{"apps": []}',
          200,
          headers: {'content-type': 'application/json'});
    });
    addTearDown(client.close);
    await tester.pumpWidget(MaterialApp(
      home: GirlsHomeShopShell(
        api: HostedGirlsApi(
            baseUri: Uri.parse('https://example.com'), client: client),
        session: const AuthenticatedSession(
            accessToken: 'test-token', expiresIn: 3600),
        onLogout: () {},
      ),
    ));
    await tester.pumpAndSettle();
    final navigator = tester.state<NavigatorState>(find.descendant(
      of: find.byType(GirlsHomeShopShell),
      matching: find.byType(Navigator),
    ));
    navigator.push<int>(MaterialPageRoute(
        builder: (_) => GirlsAppSourceEditorPage(
              api: GirlsAppManagementApi(
                  baseUri: Uri.parse('https://example.com'), client: client),
              accessToken: 'test-token',
              groupId: _groupId,
              appId: _appId,
              title: 'うさぎのおやつやさん',
              expectedRevision: 1,
            )));
    await tester.pumpAndSettle();
    expect(
      find.text('編集版を編集中。保存しても公開版は変わりません。'),
      findsNothing,
    );
    expect(find.textContaining('revision'), findsNothing);
    expect(find.text('編集版を保存'), findsOneWidget);
    final codeField = find.byKey(const Key('girls-source-editor-code'));
    await tester.tap(codeField);
    await tester.pump();
    final editableState =
        tester.state<EditableTextState>(find.byType(EditableText));
    final focusNode = editableState.widget.focusNode;
    expect(focusNode.hasFocus, isTrue);
    tester.testTextInput.log.clear();
    for (final bottom in <double>[1, 80, 180, 300]) {
      tester.view.viewInsets = FakeViewPadding(bottom: bottom);
      await tester.pump();
      expect(tester.state<EditableTextState>(find.byType(EditableText)),
          same(editableState));
      expect(focusNode.hasFocus, isTrue);
    }
    await tester.pumpAndSettle();
    expect(
        tester.testTextInput.log
            .where((call) => call.method == 'TextInput.hide'),
        isEmpty);
    expect(tester.getSize(codeField).height, greaterThan(80));
    tester.testTextInput.enterText('<html>editing works</html>');
    await tester.pump();
    expect(editableState.widget.controller.text, '<html>editing works</html>');
    final editingValue = TextEditingValue(
      text: '<html>にほんご</html>',
      selection: const TextSelection.collapsed(offset: 10),
      composing: const TextRange(start: 6, end: 10),
    );
    tester.testTextInput.updateEditingValue(editingValue);
    await tester.pump();
    for (final bottom in <double>[180, 1, 0, 1, 180, 300, 0]) {
      tester.view.viewInsets = FakeViewPadding(bottom: bottom);
      await tester.pump();
      expect(tester.state<EditableTextState>(find.byType(EditableText)),
          same(editableState));
      expect(focusNode.hasFocus, isTrue);
      expect(editableState.widget.controller.value, editingValue);
    }
    await tester.pumpAndSettle();
    expect(
        tester.testTextInput.log.where((call) =>
            call.method == 'TextInput.hide' ||
            call.method == 'TextInput.clearClient'),
        isEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'keyboard-visible source editor keeps a usable code viewport',
    (WidgetTester tester) async {
      await tester.binding.setSurfaceSize(const Size(411, 823));
      addTearDown(() => tester.binding.setSurfaceSize(null));

      final GirlsSourceArchive archive = GirlsSourceArchive.fromEntries(
        <String, Uint8List>{
          'index.html': Uint8List.fromList(
            utf8.encode(
              '<!doctype html><style>body { min-height: 100%; }</style>',
            ),
          ),
        },
      );
      final GirlsAppManagementApi api = GirlsAppManagementApi(
        baseUri: Uri.parse('https://example.com'),
        client: MockClient((http.Request request) async {
          expect(request.method, 'GET');
          expect(
            request.url.path,
            '/hosted/groups/$_groupId/apps/$_appId/source',
          );
          return http.Response.bytes(
            archive.encode(),
            200,
            headers: <String, String>{
              'content-type': 'application/zip',
              'x-minapp-source-revision': '1',
              'x-minapp-source-sha256': '0' * 64,
            },
          );
        }),
      );
      addTearDown(api.close);

      final ValueNotifier<EdgeInsets> viewInsets =
          ValueNotifier<EdgeInsets>(EdgeInsets.zero);
      addTearDown(viewInsets.dispose);

      await tester.pumpWidget(
        MaterialApp(
          builder: (BuildContext context, Widget? child) {
            return ValueListenableBuilder<EdgeInsets>(
              valueListenable: viewInsets,
              builder: (
                BuildContext context,
                EdgeInsets currentInsets,
                Widget? ignored,
              ) {
                final MediaQueryData media = MediaQuery.of(context);
                return MediaQuery(
                  data: media.copyWith(viewInsets: currentInsets),
                  child: child!,
                );
              },
            );
          },
          home: GirlsAppSourceEditorPage(
            api: api,
            accessToken: 'test-token',
            groupId: _groupId,
            appId: _appId,
            title: 'みんあぷっち',
            expectedRevision: 1,
          ),
        ),
      );
      await tester.pumpAndSettle();

      final Finder codeField = find.byKey(
        const Key('girls-source-editor-code'),
      );
      expect(codeField, findsOneWidget);
      expect(
        find.byKey(const Key('girls-source-editor-file-menu')),
        findsOneWidget,
      );
      expect(
        find.byKey(const Key('girls-source-editor-help')),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const Key('girls-source-editor-help')));
      await tester.pumpAndSettle();
      expect(
        find.byKey(const Key('girls-source-editor-help-dialog')),
        findsOneWidget,
      );
      expect(find.text('コード編集で迷ったら？'), findsOneWidget);
      expect(
        find.text('わからないところは、AIに相談しながら進めよう。'),
        findsOneWidget,
      );
      expect(find.text('使い方ガイドを見る'), findsOneWidget);
      await tester.tap(find.byKey(const Key('girls-source-editor-help-close')));
      await tester.pumpAndSettle();

      await tester.tap(codeField);
      await tester.pump();

      final EditableText beforeResize = tester.widget<EditableText>(
        find.byType(EditableText),
      );
      final FocusNode focusNode = beforeResize.focusNode;
      final EditableTextState inputState =
          tester.state<EditableTextState>(find.byType(EditableText));
      expect(focusNode.hasFocus, isTrue);

      viewInsets.value = const EdgeInsets.only(bottom: 300);
      await tester.pumpAndSettle();

      final EditableText afterResize = tester.widget<EditableText>(
        find.byType(EditableText),
      );
      expect(identical(afterResize.focusNode, focusNode), isTrue);
      expect(tester.state<EditableTextState>(find.byType(EditableText)),
          same(inputState));
      expect(afterResize.focusNode.hasFocus, isTrue);
      expect(tester.getSize(codeField).height, greaterThan(80));

      final Finder dismissKeyboard = find.byKey(
        const Key('girls-source-editor-dismiss-keyboard'),
      );
      expect(dismissKeyboard, findsOneWidget);
      expect(find.text('完了'), findsOneWidget);

      const String pasted = '<html>pasted from AI</html>';
      tester.testTextInput.enterText(pasted);
      await tester.pump();
      expect(
        tester.widget<TextField>(codeField).controller!.text,
        pasted,
      );

      tester.testTextInput.log.clear();
      await tester.tap(dismissKeyboard);
      await tester.pumpAndSettle();
      expect(focusNode.hasFocus, isFalse);
      expect(
        tester.testTextInput.log.any(
          (call) =>
              call.method == 'TextInput.hide' ||
              call.method == 'TextInput.clearClient',
        ),
        isTrue,
      );
      expect(
        tester.widget<TextField>(codeField).controller!.text,
        pasted,
      );
      expect(tester.takeException(), isNull);
    },
  );
}
