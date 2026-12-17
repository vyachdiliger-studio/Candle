import "dart:convert";

import "../domain/contributor.dart";

final _githubLogin = RegExp(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}$");

/// Reads `assets/contributors.json`: a list of objects with `name`, `github`,
/// optional `role` and optional HTTPS `avatarUrl`. Invalid entries are skipped;
/// a malformed file gives an empty list.
List<Contributor> parseContributors(String source) {
  final Object? json;
  try {
    json = jsonDecode(source);
  } on FormatException {
    return const [];
  }
  if (json is! List) return const [];
  return json.map(_contributor).nonNulls.toList();
}

Contributor? _contributor(Object? entry) {
  if (entry is! Map) return null;
  final name = entry["name"];
  final github = entry["github"];
  if (name is! String || name.trim().isEmpty) return null;
  if (github is! String || !_githubLogin.hasMatch(github.trim())) return null;
  final role = entry["role"];
  final avatar = entry["avatarUrl"];
  final avatarUrl = avatar is String ? Uri.tryParse(avatar.trim()) : null;
  final secure = avatarUrl != null && avatarUrl.isScheme("https") && avatarUrl.host.isNotEmpty;
  return Contributor(
    name: name.trim(),
    github: github.trim(),
    role: role is String ? role.trim() : "",
    avatarUrl: secure ? avatarUrl : null,
  );
}
