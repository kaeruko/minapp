import 'package:flutter/widgets.dart';

import '../hosted_guest_access.dart';

Future<void> requireGirlsRegistration(BuildContext context, String feature) {
  return HostedGuestAccessScope.requireAuthentication(
    context,
    feature: feature,
    description: '登録すると、今の作品や保存データを引き継いでこの機能を使えます。',
  );
}
