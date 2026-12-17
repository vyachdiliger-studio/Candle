import "package:candle_frontend/app/presentation/app_drawer.dart";
import "package:candle_frontend/core/platform/external_link.dart";
import "package:candle_frontend/features/settings/application/app_build_info_provider.dart";
import "package:candle_frontend/features/settings/domain/app_build_info.dart";
import "package:candle_frontend/features/user/application/user_controller.dart";
import "package:candle_frontend/features/user/domain/models/user.dart";
import "package:candle_frontend/l10n/localization.dart";
import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";
import "package:flutter_test/flutter_test.dart";

class TestUser extends UserController {
  @override
  Future<User> build() async => User(id: 1, createdAt: DateTime.utc(2026), username: "test");
}

void main() {
  Future<List<Uri>> pumpDrawer(WidgetTester tester, {bool opens = true}) async {
    final opened = <Uri>[];
    final scaffold = GlobalKey<ScaffoldState>();
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          userControllerProvider.overrideWith(TestUser.new),
          appBuildInfoProvider.overrideWith(
            (ref) async => const AppBuildInfo(version: "1.1.0", buildNumber: "5"),
          ),
          externalLinkOpenerProvider.overrideWithValue((uri) async {
            opened.add(uri);
            return opens;
          }),
        ],
        child: MaterialApp(
          locale: const Locale("en"),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(key: scaffold, drawer: const AppDrawer()),
        ),
      ),
    );
    scaffold.currentState!.openDrawer();
    await tester.pumpAndSettle();
    return opened;
  }

  testWidgets("Report a bug opens the GitHub bug form with the app version", (tester) async {
    final opened = await pumpDrawer(tester);

    await tester.tap(find.text("Report a bug"));
    await tester.pumpAndSettle();

    expect(opened, hasLength(1));
    final uri = opened.single;
    expect(uri.host, "github.com");
    expect(uri.path, "/vyachdiliger-studio/Candle/issues/new");
    expect(uri.queryParameters["template"], "bug.yml");
    expect(uri.queryParameters["env"], "Android, app 1.1.0 (5)");
    expect(find.byType(Drawer), findsNothing);
  });

  testWidgets("Report a bug explains when the link cannot be opened", (tester) async {
    await pumpDrawer(tester, opens: false);

    await tester.tap(find.text("Report a bug"));
    await tester.pumpAndSettle();

    expect(find.textContaining("Could not open the link"), findsOneWidget);
  });
}
