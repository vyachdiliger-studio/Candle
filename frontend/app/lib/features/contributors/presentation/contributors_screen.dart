import "package:candle_frontend/core/constants/app_colors.dart";
import "package:candle_frontend/core/constants/sizes.dart";
import "package:candle_frontend/core/platform/external_link.dart";
import "package:candle_frontend/l10n/localization.dart";
import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "../application/contributors_provider.dart";
import "../domain/contributor.dart";

class ContributorsScreen extends ConsumerWidget {
  const ContributorsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final contributors = ref.watch(contributorsProvider);
    return contributors.when(
      loading: () => const Center(child: CircularProgressIndicator()),
      error: (_, _) => const _EmptyState(),
      data: (list) => list.isEmpty ? const _EmptyState() : _ContributorList(list),
    );
  }
}

class _ContributorList extends ConsumerWidget {
  const _ContributorList(this.contributors);

  final List<Contributor> contributors;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    Future<void> open(Contributor contributor) async {
      final messenger = ScaffoldMessenger.of(context);
      final failed = context.l10n.openLinkFailed;
      if (!await ref.read(externalLinkOpenerProvider)(contributor.profileUrl)) {
        messenger.showSnackBar(SnackBar(content: Text(failed)));
      }
    }

    return ListView(
      padding: const EdgeInsets.all(Sizes.medium),
      children: [
        Padding(
          padding: const EdgeInsets.all(Sizes.medium),
          child: Text(context.l10n.contributorsIntro),
        ),
        for (final contributor in contributors)
          ListTile(
            leading: _Avatar(contributor),
            title: Text(contributor.name),
            subtitle: Text(_subtitle(contributor)),
            trailing: const Icon(Icons.open_in_new),
            onTap: () => open(contributor),
          ),
      ],
    );
  }
}

String _subtitle(Contributor contributor) {
  final login = "@${contributor.github}";
  if (contributor.role.isEmpty) return login;
  return "${contributor.role} · $login";
}

class _Avatar extends StatelessWidget {
  const _Avatar(this.contributor);

  final Contributor contributor;

  @override
  Widget build(BuildContext context) {
    final url = contributor.avatarUrl;
    final initial = contributor.name.characters.first.toUpperCase();
    return CircleAvatar(
      backgroundColor: AppColors.surfaceRaised,
      foregroundColor: AppColors.primary,
      foregroundImage: url == null ? null : NetworkImage(url.toString()),
      // Offline or a broken URL: keep the initial.
      onForegroundImageError: url == null ? null : (_, _) {},
      child: Text(initial),
    );
  }
}

class _EmptyState extends StatelessWidget {
  const _EmptyState();

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(Sizes.large),
        child: Text(context.l10n.contributorsEmpty, textAlign: TextAlign.center),
      ),
    );
  }
}
