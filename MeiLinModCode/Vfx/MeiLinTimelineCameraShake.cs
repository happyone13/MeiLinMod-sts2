using cznlib.Timeline;
using MegaCrit.Sts2.Core.Nodes.Rooms;

namespace MeiLinMod.MeiLinModCode.Vfx;

public static class MeiLinTimelineCameraShake
{
    public static Task PlayAsync(NCombatRoom room) => CznCameraShake.PlayImpactAsync(room);
}
