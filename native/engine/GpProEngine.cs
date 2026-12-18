using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace ProfaceGppro.Worker
{
    internal sealed partial class GpProEngine
    {
        private readonly GpProContext _ctx;
        private readonly GpProSession _session;
        private readonly GpProPartAuthoring _parts;
        public GpProEngine(GpProContext ctx)
        {
            _ctx = ctx;
            _session = new GpProSession(ctx);
            _parts = new GpProPartAuthoring(ctx, _session);
        }

        public object ParseStandaloneAddress(object b0, string addrText, bool isBit)
        {
            if (b0 == null || string.IsNullOrWhiteSpace(addrText)) return null;
            var All = GpProContext.All;
            try
            {
                // b0.hi(string addr, ad type, int length, i7 flags, cv filter, xt context, ref id)
                object adVal = Enum.ToObject(_ctx.AdType, isBit ? 1 : 4); // ad.b=1(bit), ad.d=4(16-bit word)
                Type i7Type = _ctx.B0HiM.GetParameters()[3].ParameterType;
                Type xtType = _ctx.B0HiM.GetParameters()[5].ParameterType;
                object i7Val = Enum.ToObject(i7Type, 0);
                object cvVal = Enum.ToObject(_ctx.CvType, 0x3041B70Fu & ~8u); // cv.u & ~cv.e
                object xtVal = null;
                try { xtVal = xtType.GetField("a", All)?.GetValue(null); } catch { }
                object[] args = new object[] { addrText.Trim(), adVal, 1, i7Val, cvVal, xtVal, _ctx.IdZero };
                return _ctx.B0HiM.Invoke(b0, args);
            }
            catch
            {
                return null;
            }
        }

        private Dictionary<string, object> HandleDoctor()
        {
            var All = GpProContext.All;
            int hmiCount = (int)_ctx.FiType.GetMethod("ys", All).Invoke(_ctx.FiObj, null);
            int plcCount = (int)_ctx.Al2Type.GetMethod("ais", All).Invoke(_ctx.Al2Obj, null);
            return new Dictionary<string, object>
            {
                ["status"] = "healthy",
                ["mode"] = "headless_zero_gui",
                ["gpproex_version"] = _ctx.VersionString,
                ["hmi_models_count"] = hmiCount,
                ["plc_drivers_count"] = plcCount,
                ["stdparts_loaded"] = true,
                ["process_arch"] = IntPtr.Size == 4 ? "x86" : "x64",
                ["runtime"] = Environment.Version.ToString()
            };
        }

    }
}
