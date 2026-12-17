import "package:flutter_riverpod/flutter_riverpod.dart";
import "package:url_launcher/url_launcher.dart";

/// Opens a link outside the app (browser or the app that owns the link).
/// Returns false when nothing could open it.
typedef ExternalLinkOpener = Future<bool> Function(Uri uri);

Future<bool> _openExternally(Uri uri) async {
  try {
    return await launchUrl(uri, mode: LaunchMode.externalApplication);
  } catch (_) {
    return false;
  }
}

/// Overridden in tests to capture links instead of opening them.
final externalLinkOpenerProvider = Provider<ExternalLinkOpener>((ref) => _openExternally);
