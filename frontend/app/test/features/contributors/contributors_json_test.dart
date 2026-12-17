import "dart:io";

import "package:candle_frontend/features/contributors/data/contributors_json.dart";
import "package:flutter_test/flutter_test.dart";

void main() {
  test("reads name, login, role and an HTTPS avatar", () {
    final list = parseContributors("""
[
  {
    "name": " Ada ",
    "github": "ada-l",
    "role": "Translation",
    "avatarUrl": "https://example.com/ada.png"
  }
]
""");
    expect(list, hasLength(1));
    final ada = list.single;
    expect(ada.name, "Ada");
    expect(ada.github, "ada-l");
    expect(ada.role, "Translation");
    expect(ada.avatarUrl, Uri.parse("https://example.com/ada.png"));
    expect(ada.profileUrl, Uri.parse("https://github.com/ada-l"));
  });

  test("role and avatar are optional; non-HTTPS avatars are dropped", () {
    final list = parseContributors("""
[
  {"name": "Bo", "github": "bo"},
  {"name": "Cy", "github": "cy", "avatarUrl": "http://example.com/cy.png"},
  {"name": "Di", "github": "di", "avatarUrl": "javascript:alert(1)"}
]
""");
    expect(list.map((c) => c.name), ["Bo", "Cy", "Di"]);
    expect(list.map((c) => c.role), everyElement(""));
    expect(list.map((c) => c.avatarUrl), everyElement(isNull));
  });

  test("skips entries without a name or with an invalid GitHub login", () {
    final list = parseContributors("""
[
  {"github": "no-name"},
  {"name": " ", "github": "blank"},
  {"name": "Spaces", "github": "bad login"},
  {"name": "Path", "github": "../evil"},
  {"name": "Number", "github": 42},
  "just a string",
  {"name": "Ok", "github": "ok"}
]
""");
    expect(list.map((c) => c.github), ["ok"]);
  });

  test("malformed or empty JSON gives an empty list", () {
    expect(parseContributors(""), isEmpty);
    expect(parseContributors("not json"), isEmpty);
    expect(parseContributors("{\"name\": \"Ada\"}"), isEmpty);
    expect(parseContributors("[]"), isEmpty);
  });

  test("the bundled contributors.json is valid", () {
    final source = File("assets/contributors.json").readAsStringSync();
    expect(parseContributors(source), isNotEmpty);
  });
}
