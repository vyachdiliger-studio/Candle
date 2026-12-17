import "package:candle_frontend/core/config/app_config.dart";
import "package:flutter/foundation.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "../domain/app_build_info.dart";
import "../domain/bug_report.dart";
import "app_build_info_provider.dart";

/// Platform name as a reporter would write it.
String currentPlatformName() {
  if (kIsWeb) return "Web";
  return switch (defaultTargetPlatform) {
    TargetPlatform.android => "Android",
    TargetPlatform.iOS => "iOS",
    TargetPlatform.macOS => "macOS",
    TargetPlatform.windows => "Windows",
    TargetPlatform.linux => "Linux",
    TargetPlatform.fuchsia => "Fuchsia",
  };
}

/// Link to a new GitHub bug report. Missing build information still gives a
/// usable link with the platform only.
final bugReportUriProvider = FutureProvider<Uri>((ref) async {
  AppBuildInfo? build;
  try {
    build = await ref.watch(appBuildInfoProvider.future);
  } catch (_) {
    build = null;
  }
  return bugReportUri(
    repositoryUrl: AppConfig.repositoryUrl,
    platform: currentPlatformName(),
    build: build,
  );
});
