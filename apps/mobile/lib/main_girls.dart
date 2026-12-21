import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'girls/girls_persistent_app.dart';
import 'girls/hosted_girls_api.dart';
import 'girls_hosted_endpoint_source.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final Uri hostedApiBaseUri = await loadGirlsHostedBaseUri();

  runApp(
    GirlsPersistentApp(
      api: HostedGirlsApi(
        baseUri: hostedApiBaseUri,
        anonymousStorage: const FlutterSecureStorage(),
      ),
    ),
  );
}
