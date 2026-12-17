import "package:flutter_riverpod/flutter_riverpod.dart";

import "../data/asset_contributor_repository.dart";
import "../domain/contributor.dart";
import "../domain/contributor_repository.dart";

final contributorRepositoryProvider = Provider<ContributorRepository>(
  (ref) => const AssetContributorRepository(),
);

final contributorsProvider = FutureProvider<List<Contributor>>(
  (ref) => ref.watch(contributorRepositoryProvider).contributors(),
);
