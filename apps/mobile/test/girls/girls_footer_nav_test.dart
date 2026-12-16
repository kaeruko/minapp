import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show rootBundle;
import 'package:flutter_test/flutter_test.dart';
import 'package:minapp_mobile/girls/girls_footer_nav.dart';

void main() {
  test('Girls footer destinations are home groups shop apps more', () {
    expect(
      GirlsFooterTab.values.map((GirlsFooterTab tab) => tab.name).toList(),
      <String>['home', 'groups', 'shop', 'apps', 'more'],
    );
    expect(
      GirlsFooterTab.values.map((GirlsFooterTab tab) => tab.label).toList(),
      <String>['ホーム', 'グループ', 'ショップ', 'アプリ', 'その他'],
    );
  });

  test('Girls footer mapper colors only the selected hill', () {
    const GirlsFooterColorMapper mapper =
        GirlsFooterColorMapper(GirlsFooterTab.groups);

    expect(
      mapper.substitute(
        'tab-home',
        'rect',
        'fill',
        const Color(0xFF010101),
      ),
      const Color(0x80FCF5E9),
    );
    expect(
      mapper.substitute(
        'tab-groups',
        'rect',
        'fill',
        const Color(0xFF020202),
      ),
      const Color(0xADF9DDE8),
    );
    expect(
      mapper.substitute(
        'footer-outline',
        'path',
        'stroke',
        const Color(0xFFF3DAA8),
      ),
      const Color(0xFFF3DAA8),
    );
  });

  testWidgets('footer is solid white only inside its cloud silhouette', (
    WidgetTester tester,
  ) async {
    final String svg = await rootBundle.loadString(
      'assets/girls/girls_footer_base.svg',
    );
    final int surfaceIndex = svg.indexOf('id="footer-surface"');
    final int tabsIndex = svg.indexOf('id="tab-home"');
    final int outlineIndex = svg.indexOf('id="footer-outline"');
    expect(surfaceIndex, greaterThan(0));
    expect(tabsIndex, greaterThan(surfaceIndex));
    expect(outlineIndex, greaterThan(tabsIndex));

    final RegExp surface = RegExp(
      r'<path\s+id="footer-surface"[\s\S]*?d="([^"]+)"[\s\S]*?style="fill:#ffffff;fill-opacity:1;stroke:none"',
    );
    final RegExp outline = RegExp(
      r'<path\s+id="footer-outline"[\s\S]*?d="([^"]+)"',
    );
    final RegExpMatch? surfaceMatch = surface.firstMatch(svg);
    final RegExpMatch? outlineMatch = outline.firstMatch(svg);
    expect(surfaceMatch, isNotNull);
    expect(outlineMatch, isNotNull);
    expect(surfaceMatch!.group(1), outlineMatch!.group(1),
        reason: 'Only the cloud outline must be painted white.');
    expect(svg.contains('<rect'), isFalse,
        reason: 'The area outside the cloud must remain transparent.');

    final GirlsFooterColorMapper mapper =
        const GirlsFooterColorMapper(GirlsFooterTab.home);
    final Color inactive =
        mapper.substitute(null, 'ellipse', 'fill', const Color(0xFF020202));
    final Color active =
        mapper.substitute(null, 'ellipse', 'fill', const Color(0xFF010101));
    expect(inactive.a, greaterThan(0));
    expect(inactive.a, lessThan(1));
    expect(active.a, greaterThan(inactive.a));
    expect(active.a, lessThan(1));
  });

  testWidgets('Girls footer SVG and five illustrated destinations render', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          bottomNavigationBar: GirlsFooterNav(
            selectedTab: GirlsFooterTab.groups,
            enabledTabs: <GirlsFooterTab>{GirlsFooterTab.groups},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    for (final GirlsFooterTab tab in GirlsFooterTab.values) {
      expect(
        find.byKey(ValueKey<String>('girls-footer-${tab.name}')),
        findsOneWidget,
      );
      expect(find.image(AssetImage(tab.assetName)), findsOneWidget);
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('shop scope routes shop footer even when page omits it', (
    WidgetTester tester,
  ) async {
    int shopOpens = 0;

    await tester.pumpWidget(
      MaterialApp(
        home: GirlsFooterNavigationScope(
          onOpenShop: () => shopOpens += 1,
          child: const Scaffold(
            bottomNavigationBar: GirlsFooterNav(
              selectedTab: GirlsFooterTab.home,
              enabledTabs: <GirlsFooterTab>{GirlsFooterTab.home},
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    final Finder shop = find.byKey(const ValueKey<String>('girls-footer-shop'));
    expect(shop, findsOneWidget);

    await tester.tap(shop);
    await tester.pump();
    expect(shopOpens, 1);
  });
}
