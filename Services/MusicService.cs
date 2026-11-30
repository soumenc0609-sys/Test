namespace AnimatedVideoStudio.Services;

/// <summary>
/// Finds the beat of an uploaded song so the characters can dance on it, and mixes the song with the voices.
/// The beat finder is simple (loudness jumps + autocorrelation for the tempo) – good for songs with a clear rhythm.
/// </summary>
public static class MusicService
{
    private const int Rate = 11025;
    private const int Hop = 256;          // ≈ 23 ms

    public sealed record Beats(double Bpm, double Offset, double Length, List<double> Times);

    /// <param name="wavPath">mono 16-bit WAV at 11025 Hz (made with ffmpeg)</param>
    public static Beats Analyze(string wavPath)
    {
        var pcm = WavUtil.Read(wavPath);
        var data = pcm.Data;
        int n = data.Length / 2;
        double length = (double)n / Rate;
        int frames = n / Hop;
        if (frames < 64) return new Beats(120, 0, length, Grid(120, 0, length));

        // loudness per frame (log energy) → onset strength (only increases count)
        var energy = new double[frames];
        for (int f = 0; f < frames; f++)
        {
            double sum = 0;
            for (int i = 0; i < Hop * 2 && (f * Hop + i) < n; i++)
            {
                short s = (short)(data[2 * (f * Hop + i)] | (data[2 * (f * Hop + i) + 1] << 8));
                sum += (double)s * s;
            }
            energy[f] = Math.Log10(1 + sum / (Hop * 2));
        }
        var onset = new double[frames];
        for (int f = 1; f < frames; f++) onset[f] = Math.Max(0, energy[f] - energy[f - 1]);
        double mean = onset.Average();
        for (int f = 0; f < frames; f++) onset[f] = Math.Max(0, onset[f] - mean);

        // tempo: autocorrelation between 70 and 180 BPM, gently preferring ~115 BPM
        double fps = (double)Rate / Hop;
        // how well the song matches a beat grid of this tempo (comb over 1, 2 and 4 beats)
        double Score(double bpm)
        {
            double lag = fps * 60 / bpm, acc = 0;
            foreach (var mult in new[] { 1.0, 2.0, 4.0 })
            {
                double l = lag * mult;
                for (int f = 0; f + l + 1 < frames; f++)
                {
                    int l0 = (int)(f + l);
                    double frac = f + l - l0;
                    acc += onset[f] * (onset[l0] * (1 - frac) + onset[l0 + 1] * frac) / mult;
                }
            }
            double weight = Math.Exp(-Math.Pow(Math.Log2(bpm / 115.0), 2) / 0.5);
            return acc * (0.85 + 0.15 * weight);
        }
        double tempo = 120, best = double.MinValue;
        for (double bpm = 70; bpm <= 180; bpm += 1)
        {
            var sc = Score(bpm);
            if (sc > best) { best = sc; tempo = bpm; }
        }
        double coarse = tempo;
        for (double bpm = coarse - 1; bpm <= coarse + 1; bpm += 0.05)   // fine tuning
        {
            var sc = Score(bpm);
            if (sc > best) { best = sc; tempo = bpm; }
        }
        double bestLag = fps * 60 / tempo;

        // phase: where the beats hit the most onsets
        double bestPhase = 0, bestSum = double.MinValue;
        for (int p = 0; p < (int)bestLag; p++)
        {
            double sum = 0;
            for (double f = p; f < frames; f += bestLag) sum += onset[(int)f];
            if (sum > bestSum)
            {
                bestSum = sum;
                bestPhase = p;
            }
        }
        double offset = bestPhase / fps;
        return new Beats(Math.Round(tempo, 1), offset, length, Grid(tempo, offset, length));
    }

    private static List<double> Grid(double bpm, double offset, double length)
    {
        var list = new List<double>();
        for (double t = offset; t < length; t += 60 / bpm) list.Add(Math.Round(t, 3));
        return list;
    }
}
