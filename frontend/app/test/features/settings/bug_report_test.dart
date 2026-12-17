import "package:candle_frontend/features/settings/domain/app_build_info.dart";
import "package:candle_frontend/features/settings/domain/bug_report.dart";
import "package:flutter_test/flutter_test.dart";

void main() {
  test("prefills platform, version and build number", () {
    final uri = bugReportUri(
      repositoryUrl: "https://github.com/owner/repo",
      platform: "iOS",
      build: const AppBuildInfo(version: "1.1.0", buildNumber: "7"),
    );
    expect(uri.toString(), startsWith("https://github.com/owner/repo/issues/new?"));
    expect(uri.queryParameters, {"template": "bug.yml", "env": "iOS, app 1.1.0 (7)"});
  });

  test("tolerates a trailing slash in the repository URL", () {
    final uri = bugReportUri(repositoryUrl: "https://github.com/owner/repo/", platform: "Web");
    expect(uri.path, "/owner/repo/issues/new");
  });

  test("falls back to the platform when the version is unknown", () {
    expect(bugReportEnvironment("Web", null), "Web");
    expect(bugReportEnvironment("Web", const AppBuildInfo(version: " ", buildNumber: "")), "Web");
    expect(
      bugReportEnvironment("Android", const AppBuildInfo(version: "1.1.0", buildNumber: "")),
      "Android, app 1.1.0",
    );
  });
}
