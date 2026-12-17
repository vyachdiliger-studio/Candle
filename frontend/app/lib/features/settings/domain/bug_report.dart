import "app_build_info.dart";

/// Text for the "Platform and app version" field of the GitHub bug form,
/// for example `Android, app 1.1.0 (5)`.
String bugReportEnvironment(String platform, AppBuildInfo? build) {
  final version = build?.version.trim() ?? "";
  if (version.isEmpty) return platform;
  final number = build!.buildNumber.trim();
  return number.isEmpty ? "$platform, app $version" : "$platform, app $version ($number)";
}

/// The repository's "Bug report" issue form (`.github/ISSUE_TEMPLATE/bug.yml`)
/// with the environment field (`env`) prefilled.
Uri bugReportUri({
  required String repositoryUrl,
  required String platform,
  AppBuildInfo? build,
}) {
  final repository = Uri.parse(repositoryUrl);
  final path = repository.path.replaceFirst(RegExp(r"/+$"), "");
  return repository.replace(
    path: "$path/issues/new",
    queryParameters: {"template": "bug.yml", "env": bugReportEnvironment(platform, build)},
  );
}
