import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:minapp_mobile/api.dart';
import 'package:minapp_mobile/girls/girls_community.dart';
import 'package:minapp_mobile/girls/girls_session_store.dart';
import 'package:minapp_mobile/girls/hosted_girls_api.dart';

const FlutterSecureStorage _storage = FlutterSecureStorage();
const String _workspaceId = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
const Map<String, Object?> _guestGroups = <String, Object?>{
  'groups': <Object?>[
    <String, Object?>{
      'group_id': _workspaceId,
      'name': 'わたしの作業スペース',
      'role': 'owner',
      'status': 'active',
      'personal_workspace': true,
    },
  ],
};
const Map<String, Object?> _registeredGroups = <String, Object?>{
  'groups': <Object?>[
    <String, Object?>{
      'group_id': girlsCommunityGroupId,
      'name': girlsCommunityGroupName,
      'role': 'member',
      'status': 'active',
    },
  ],
};

http.Response _json(Object value, [int status = 200]) => http.Response(
      jsonEncode(value),
      status,
      headers: const <String, String>{'content-type': 'application/json'},
    );

http.Response _authenticated(String accessToken, [String? refreshToken]) =>
    _json(
      <String, Object?>{
        'state': 'authenticated',
        'expires_in': 3600,
        'token_type': 'Bearer',
        'access_token': accessToken,
        if (refreshToken != null) 'refresh_token': refreshToken,
      },
    );

http.Response _expired() => _json(
      <String, Object?>{'error': 'invalid_refresh_token', 'message': 'expired'},
      401,
    );

class _RegisteredStore implements GirlsSessionStore {
  String? token;

  @override
  Future<String?> readRefreshToken() async => token;

  @override
  Future<void> writeRefreshToken(String value) async => token = value;

  @override
  Future<void> clearRefreshToken() async => token = null;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues(<String, String>{}));

  HostedGirlsApi api(MockClient client, _RegisteredStore registered) =>
      HostedGirlsApi(
        baseUri: Uri.parse('https://girls-api.example.com'),
        client: client,
        sessionStore: registered,
        anonymousStorage: _storage,
      );

  test(
      'first boot retries the same anonymous identity after an interrupted response',
      () async {
    final _RegisteredStore registered = _RegisteredStore();
    final List<Object?> starts = <Object?>[];
    final MockClient client = MockClient((http.Request request) async {
      switch (request.url.path) {
        case '/hosted/account/anonymous':
          starts.add(jsonDecode(request.body));
          expect(await _storage.readAll(), isNotEmpty);
          if (starts.length == 1)
            throw http.ClientException('connection interrupted');
          return _authenticated('guest-access', 'guest-refresh');
        case '/auth/refresh':
          expect(jsonDecode(request.body),
              <String, Object?>{'refresh_token': 'guest-refresh'});
          return _authenticated('guest-restored');
        case '/hosted/groups':
          return _json(_guestGroups);
      }
      fail('Unexpected request: ${request.url.path}');
    });
    addTearDown(client.close);

    await expectLater(api(client, registered).restoreSession(),
        throwsA(isA<http.ClientException>()));
    expect(
        (await api(client, registered).restoreSession())?.isAnonymous, isTrue);
    final AuthenticatedSession? restarted =
        await api(client, registered).restoreSession();
    expect(restarted?.accessToken, 'guest-restored');
    expect(restarted?.isAnonymous, isTrue);
    expect(starts, hasLength(2));
    expect(starts.first, starts.last);
    expect((starts.first! as Map<String, Object?>)['resume_only'], isFalse);
    expect(registered.token, isNull);
  });

  test('expired anonymous session attempts only existing-identity sign-in',
      () async {
    final _RegisteredStore registered = _RegisteredStore();
    final List<Map<String, Object?>> requests = <Map<String, Object?>>[];
    final MockClient client = MockClient((http.Request request) async {
      switch (request.url.path) {
        case '/hosted/account/anonymous':
          requests.add(jsonDecode(request.body) as Map<String, Object?>);
          return requests.length == 1
              ? _authenticated('guest-access', 'guest-refresh')
              : _json(<String, Object?>{
                  'error': 'invalid_credentials',
                  'message': 'revoked'
                }, 401);
        case '/auth/refresh':
          return _expired();
        case '/hosted/groups':
          return _json(_guestGroups);
      }
      fail('Unexpected request: ${request.url.path}');
    });
    addTearDown(client.close);
    await api(client, registered).restoreSession();

    final Map<String, String> saved = await _storage.readAll();
    await expectLater(
        api(client, registered).restoreSession(), throwsA(isA<ApiException>()));
    expect(requests, hasLength(2));
    expect(requests.last,
        <String, Object?>{...requests.first, 'resume_only': true});
    expect(await _storage.readAll(), saved);
  });

  test('existing login leaves the device guest unchanged even if refresh fails',
      () async {
    final _RegisteredStore registered = _RegisteredStore();
    int starts = 0;
    final MockClient client = MockClient((http.Request request) async {
      switch (request.url.path) {
        case '/hosted/account/anonymous':
          starts += 1;
          return _authenticated('guest-access', 'guest-refresh');
        case '/auth/login':
          return _authenticated('registered-access', 'registered-refresh');
        case '/auth/refresh':
          return _expired();
        case '/hosted/groups':
          return _json(request.headers['authorization'] == 'Bearer guest-access'
              ? _guestGroups
              : _registeredGroups);
      }
      fail('Unexpected request: ${request.url.path}');
    });
    addTearDown(client.close);
    final HostedGirlsApi girlsApi = api(client, registered);
    await girlsApi.restoreSession();
    final Map<String, String> saved = await _storage.readAll();
    final AuthenticatedSession registeredSession = await girlsApi.login(
        'existing', 'example-password') as AuthenticatedSession;
    expect(registeredSession.isAnonymous, isFalse);
    await expectLater(girlsApi.restoreSession(), throwsA(isA<ApiException>()));
    expect(registered.token, 'registered-refresh');
    expect(await _storage.readAll(), saved);
    expect(starts, 1);
  });
}
