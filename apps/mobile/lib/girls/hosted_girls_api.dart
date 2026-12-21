import 'dart:convert';
import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

import '../api.dart';
import '../hosted_consumer_api.dart';
import '../hosted_edition.dart';
import '../refreshable_auth_client.dart';
import 'girls_session_store.dart';

export '../hosted_api.dart';

/// Girls compatibility name for the edition-neutral hosted consumer API.
class HostedGirlsApi extends HostedConsumerApi {
  HostedGirlsApi({
    required super.baseUri,
    http.Client? client,
    GirlsSessionStore? sessionStore,
    FlutterSecureStorage? anonymousStorage,
  })  : _anonymousStorage = anonymousStorage,
        super(
          edition: HostedEditions.girls,
          client: client,
          sessionStore: sessionStore,
        );

  static const String _anonymousSessionKey =
      'minapp_girls_anonymous_session_v1';
  final FlutterSecureStorage? _anonymousStorage;
  Future<AuthenticatedSession>? _startingAnonymous;

  bool get supportsAnonymous => _anonymousStorage != null;

  @override
  bool get requiresPersistentLogin => supportsAnonymous;

  @override
  Future<List<HostedGroup>> listGroups(String accessToken) {
    if (!supportsAnonymous) return super.listGroups(accessToken);
    return HostedApi(baseUri: baseUri, client: httpClient)
        .listGroupsWithPersonalWorkspace(accessToken);
  }

  @override
  Future<AuthenticatedSession?> restoreSession() async {
    final AuthenticatedSession? registered = await super.restoreSession();
    final FlutterSecureStorage? storage = _anonymousStorage;
    if (registered != null || storage == null) return registered;

    final Future<AuthenticatedSession> operation =
        _startingAnonymous ??= _restoreAnonymous(storage);
    try {
      return await operation;
    } finally {
      if (identical(_startingAnonymous, operation)) _startingAnonymous = null;
    }
  }

  Future<AuthenticatedSession> _restoreAnonymous(
      FlutterSecureStorage storage) async {
    final RefreshableAuthClient auth = RefreshableAuthClient(
      baseUri: baseUri,
      client: httpClient,
    );
    final String? raw = await storage.read(key: _anonymousSessionKey);
    final Map<String, Object?> record;
    if (raw == null) {
      final Random random = Random.secure();
      String randomHex(int bytes) => List<String>.generate(
            bytes,
            (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0'),
          ).join();
      record = <String, Object?>{
        'endpoint': baseUri.toString(),
        'installation_id': randomHex(16),
        'secret': randomHex(32),
      };
      // Persist the bootstrap key before the network request so an interrupted
      // response can be retried against the same Cognito identity.
      await storage.write(key: _anonymousSessionKey, value: jsonEncode(record));
    } else {
      final Object? decoded = jsonDecode(raw);
      if (decoded is! Map<String, Object?>) {
        throw const FormatException(
            'Saved Girls anonymous session is invalid.');
      }
      record = decoded;
    }

    final Object? refresh = record['refresh_token'];
    final Object? installation = record['installation_id'];
    final Object? secret = record['secret'];
    final bool active = record.containsKey('refresh_token');
    if (record['endpoint'] != baseUri.toString() ||
        record.length != (active ? 4 : 3) ||
        installation is! String ||
        !RegExp(r'^[0-9a-f]{32}$').hasMatch(installation) ||
        secret is! String ||
        !RegExp(r'^[0-9a-f]{64}$').hasMatch(secret) ||
        (active && (refresh is! String || refresh.isEmpty))) {
      throw const FormatException(
          'Saved Girls anonymous credentials are invalid.');
    }

    Future<RefreshableAuthenticatedResult> signIn(
        {required bool resumeOnly}) async {
      final RefreshableAuthenticatedResult result = await auth.startAnonymous(
        installationId: installation,
        secret: secret,
        resumeOnly: resumeOnly,
      );
      await storage.write(
        key: _anonymousSessionKey,
        value: jsonEncode(<String, Object?>{
          'endpoint': baseUri.toString(),
          'installation_id': installation,
          'secret': secret,
          'refresh_token': result.refreshToken!,
        }),
      );
      return result;
    }

    final RefreshableAuthenticatedResult result;
    if (refresh is String) {
      result = await auth
          .refresh(refresh)
          .onError<ApiException>((error, stackTrace) {
        if (error.statusCode == 401 && error.code == 'invalid_refresh_token') {
          return signIn(resumeOnly: true);
        }
        Error.throwWithStackTrace(error, stackTrace);
      });
    } else {
      result = await signIn(resumeOnly: false);
    }
    final List<HostedGroup> groups = await listGroups(result.accessToken);
    final List<HostedGroup> workspaces =
        groups.where((group) => group.isPersonalWorkspace).toList();
    if (workspaces.length != 1) {
      throw StateError(
          'Girls anonymous session requires one personal workspace.');
    }
    return AuthenticatedSession(
      accessToken: result.accessToken,
      expiresIn: result.expiresIn,
      isAnonymous: true,
      workspaceGroupId: workspaces.single.groupId,
    );
  }

  Future<HostedRegistrationResult> registerAnonymous({
    required AuthenticatedSession anonymous,
    required String loginId,
    required String password,
    required HostedLegalBundle legal,
  }) {
    if (!anonymous.isAnonymous)
      throw StateError('An anonymous session is required.');
    return HostedApi(baseUri: baseUri, client: httpClient).registerAnonymous(
      accessToken: anonymous.accessToken,
      loginId: loginId,
      password: password,
      legal: legal,
    );
  }

  Future<void> clearConvertedAnonymousSession() async {
    await _anonymousStorage?.delete(key: _anonymousSessionKey);
  }
}
