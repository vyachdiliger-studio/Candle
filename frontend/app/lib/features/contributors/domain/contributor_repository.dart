import "contributor.dart";

abstract interface class ContributorRepository {
  /// Never throws: an unreadable source gives an empty list.
  Future<List<Contributor>> contributors();
}
