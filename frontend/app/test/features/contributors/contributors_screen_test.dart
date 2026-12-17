import "package:candle_frontend/core/platform/external_link.dart";
import "package:candle_frontend/features/contributors/application/contributors_provider.dart";
import "package:candle_frontend/features/contributors/domain/contributor.dart";
import "package:candle_frontend/features/contributors/domain/contributor_repository.dart";
import "package:candle_frontend/features/contributors/presentation/contributors_screen.dart";
import "package:candle_frontend/l10n/localization.dart";
import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";
import "package:flutter_test/flutter_test.dart";

class FakeContributors implements ContributorRepository {
  const FakeContributors(this.list);

  final List<Contributor> list;

  @override
  Future<List<Contributor>> contributors() async => list;
}

void main() {
  Future<List<Uri>> pumpScreen(WidgetTester tester, List<Contributor> list) async {
    final opened = <Uri>[];
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          contributorRepositoryProvider.overrideWithValue(FakeContributors(list)),
          externalLinkOpenerProvider.overrideWithValue((uri) async {
            opened.add(uri);
            return true;
          }),
        ],
        child: MaterialApp(
          locale: const Locale("en"),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Scaffold(body: ContributorsScreen()),
        ),
      ),
    );
    await tester.pumpAndSettle();
    return opened;
  }

  testWidgets("lists contributors and opens a GitHub profile on tap", (tester) async {
    const contributors = [
      Contributor(name: "Ada", github: "ada-l", role: "Translation"),
      Contributor(name: "Bo", github: "bo"),
    ];
    final opened = await pumpScreen(tester, contributors);

    expect(find.text("Ada"), findsOneWidget);
    expect(find.text("Translation · @ada-l"), findsOneWidget);
    expect(find.text("Bo"), findsOneWidget);
    expect(find.text("@bo"), findsOneWidget);
    expect(find.text("A"), findsOneWidget);

    await tester.tap(find.text("Ada"));
    await tester.pumpAndSettle();

    expect(opened, [Uri.parse("https://github.com/ada-l")]);
  });

  testWidgets("shows an empty state without contributors", (tester) async {
    await pumpScreen(tester, const []);

    expect(find.text("The list of contributors is not available right now."), findsOneWidget);
    expect(find.byType(ListTile), findsNothing);
  });
}
