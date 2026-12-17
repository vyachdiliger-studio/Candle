/// A person credited on the Contributors screen.
class Contributor {
  const Contributor({required this.name, required this.github, this.role = "", this.avatarUrl});

  final String name;

  /// GitHub login, without "@".
  final String github;

  /// Free text from `assets/contributors.json`, shown as written.
  final String role;
  final Uri? avatarUrl;

  Uri get profileUrl => Uri.https("github.com", "/$github");
}
