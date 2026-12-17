import "package:flutter/services.dart";

import "../domain/contributor.dart";
import "../domain/contributor_repository.dart";
import "contributors_json.dart";

/// Contributors bundled with the app, so the screen works offline.
class AssetContributorRepository implements ContributorRepository {
  const AssetContributorRepository({this.bundle, this.path = "assets/contributors.json"});

  final AssetBundle? bundle;
  final String path;

  @override
  Future<List<Contributor>> contributors() async {
    try {
      return parseContributors(await (bundle ?? rootBundle).loadString(path));
    } catch (_) {
      return const [];
    }
  }
}
