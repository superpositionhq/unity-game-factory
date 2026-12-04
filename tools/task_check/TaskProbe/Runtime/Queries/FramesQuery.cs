using System;
using System.Collections.Generic;
using UnityEngine;

namespace TaskProbe
{
    [ProbeQuery("frames")]
    public sealed class FramesQuery : Query
    {
        double[] rect, against;
        double from, diff;
        int count, frames, pairs, width, height;
        Color32[] previous;
        double changedMax, changedSum, lumaSum, lumaMin = 255, lumaMax, lastLuma, dropMax, riseMax;
        double r, g, b, againstR, againstG, againstB;

        public override void Load()
        {
            rect = ReadRect("rect") ?? new[] { 0.0, 0.0, 1.0, 1.0 };
            against = ReadRect("against");
            from = Math.Max(0, ReadNumber("from", 0));
            diff = Math.Min(255, Math.Max(0, ReadNumber("diff", 8)));
            count = (int)Math.Min(1200, Math.Max(2, ReadNumber("count", 120)));
        }

        double ReadNumber(string key, double fallback) =>
            Def.TryGetValue(key, out var value) && value is double number ? number : fallback;

        double[] ReadRect(string key)
        {
            if (!Def.TryGetValue(key, out var value) || !(value is List<object> list) || list.Count != 4) return null;
            var result = new double[4];
            for (var i = 0; i < result.Length; i++)
            {
                if (!(list[i] is double number)) return null;
                result[i] = Math.Min(1, Math.Max(0, number));
            }
            return result;
        }

        public bool WantsFrame(double t) => t >= from && frames < count;

        public void Capture(FrameImage frame)
        {
            if (frame.Width <= 0 || frame.Height <= 0) return;
            frame.Area(rect, out var x0, out var y0, out var x1, out var y1);
            var pixels = (x1 - x0) * (y1 - y0);
            var compare = previous != null && frame.Width == width && frame.Height == height;
            if (!compare) previous = new Color32[pixels];
            width = frame.Width;
            height = frame.Height;
            int i = 0, changed = 0;
            double red = 0, green = 0, blue = 0;
            for (var y = y0; y < y1; y++)
                for (var x = x0; x < x1; x++, i++)
                {
                    var pixel = frame.At(x, y);
                    if (compare)
                    {
                        var old = previous[i];
                        if (Math.Max(Math.Abs(pixel.r - old.r), Math.Max(Math.Abs(pixel.g - old.g), Math.Abs(pixel.b - old.b))) > diff)
                            changed++;
                    }
                    previous[i] = pixel;
                    red += pixel.r;
                    green += pixel.g;
                    blue += pixel.b;
                }
            r += red / pixels;
            g += green / pixels;
            b += blue / pixels;
            var luma = Find.Luminance(red, green, blue) / pixels;
            if (compare)
            {
                var share = changed / (double)pixels;
                changedMax = Math.Max(changedMax, share);
                changedSum += share;
                var step = (luma - lastLuma) / Math.Max(lastLuma, 1);
                riseMax = Math.Max(riseMax, step);
                dropMax = Math.Max(dropMax, -step);
                pairs++;
            }
            lastLuma = luma;
            lumaSum += luma;
            lumaMin = Math.Min(lumaMin, luma);
            lumaMax = Math.Max(lumaMax, luma);
            if (against != null) CaptureAgainst(frame);
            if (++frames == count) previous = null;
        }

        void CaptureAgainst(FrameImage frame)
        {
            frame.Area(against, out var x0, out var y0, out var x1, out var y1);
            var pixels = (double)(x1 - x0) * (y1 - y0);
            double red = 0, green = 0, blue = 0;
            for (var y = y0; y < y1; y++)
                for (var x = x0; x < x1; x++)
                {
                    var pixel = frame.At(x, y);
                    red += pixel.r;
                    green += pixel.g;
                    blue += pixel.b;
                }
            againstR += red / pixels;
            againstG += green / pixels;
            againstB += blue / pixels;
        }

        public override void Sample(double t, Dictionary<string, object> sample)
        {
            var value = new Dictionary<string, object>(StringComparer.Ordinal) { ["frames"] = (double)frames };
            if (frames > 0)
            {
                value["luma_mean"] = lumaSum / frames;
                value["luma_min"] = lumaMin;
                value["luma_max"] = lumaMax;
                value["swing"] = (lumaMax - lumaMin) / Math.Max(lumaMax, 1);
                value["r"] = r / frames;
                value["g"] = g / frames;
                value["b"] = b / frames;
                if (against != null)
                    value["gap"] = Math.Max(Math.Abs(r - againstR), Math.Max(Math.Abs(g - againstG), Math.Abs(b - againstB))) / frames;
            }
            if (pairs > 0)
            {
                value["changed_max"] = changedMax;
                value["changed_mean"] = changedSum / pairs;
                value["drop_max"] = dropMax;
                value["rise_max"] = riseMax;
                value["step_max"] = Math.Max(dropMax, riseMax);
            }
            sample["value"] = value;
        }
    }
}
