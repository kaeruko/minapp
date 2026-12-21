import '../hosted_api.dart';
import '../hosted_edition.dart';

const String girlsCommunityGroupId = HostedEditions.girlsCommunityGroupId;
const String girlsCommunityGroupName = HostedEditions.girlsCommunityGroupName;

bool isGirlsCommunityGroup(HostedGroup group) =>
    HostedEditions.girls.community.matches(group);

HostedGroup requireGirlsCommunityGroup(List<HostedGroup> groups) =>
    HostedEditions.girls.community.requireFrom(groups);

HostedGroup requireGirlsWorkspace(List<HostedGroup> groups,
    {required bool anonymous}) {
  final List<HostedGroup> personal =
      groups.where((HostedGroup group) => group.isPersonalWorkspace).toList();
  if (personal.length == 1) return personal.single;
  if (personal.isNotEmpty || anonymous) {
    throw StateError('Girls account has an invalid personal workspace.');
  }
  return requireGirlsCommunityGroup(groups);
}

List<HostedGroup> girlsPrivateGroups(List<HostedGroup> groups) =>
    HostedEditions.girls.community.privateGroupsFrom(groups);
