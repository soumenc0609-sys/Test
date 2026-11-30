using System.Text;

namespace AnimatedVideoStudio.Services;

/// <summary>Tiny WAV reader/writer so scenes can be joined with exact timings.</summary>
public static class WavUtil
{
    public sealed record Pcm(int SampleRate, short Channels, short Bits, byte[] Data)
    {
        public int BytesPerSecond => SampleRate * Channels * Bits / 8;
        public double Seconds => Data.Length / (double)BytesPerSecond;
    }

    public static Pcm Read(string path)
    {
        using var br = new BinaryReader(File.OpenRead(path));
        if (Tag(br) != "RIFF") throw new InvalidDataException("Not a WAV file: " + path);
        br.ReadInt32();
        if (Tag(br) != "WAVE") throw new InvalidDataException("Not a WAV file: " + path);

        int rate = 0; short ch = 0, bits = 0;
        byte[]? data = null;
        while (br.BaseStream.Position + 8 <= br.BaseStream.Length)
        {
            string id = Tag(br);
            long size = br.ReadUInt32();
            long remaining = br.BaseStream.Length - br.BaseStream.Position;
            if (size > remaining) size = remaining;

            if (id == "fmt ")
            {
                br.ReadInt16();           // format
                ch = br.ReadInt16();
                rate = br.ReadInt32();
                br.ReadInt32();           // byte rate
                br.ReadInt16();           // block align
                bits = br.ReadInt16();
                if (size > 16) br.ReadBytes((int)(size - 16));
            }
            else if (id == "data")
            {
                data = br.ReadBytes((int)size);
            }
            else
            {
                br.BaseStream.Seek(size, SeekOrigin.Current);
            }
            if (size % 2 == 1 && br.BaseStream.Position < br.BaseStream.Length) br.ReadByte();
        }
        if (data is null || rate == 0) throw new InvalidDataException("WAV has no audio data: " + path);
        return new Pcm(rate, ch, bits, data);
    }

    public static byte[] Silence(int rate, short channels, short bits, double seconds)
    {
        int blockAlign = channels * bits / 8;
        return new byte[(int)(seconds * rate) * blockAlign];
    }

    public static void Write(string path, int rate, short channels, short bits, byte[] data)
    {
        using var bw = new BinaryWriter(File.Create(path));
        int blockAlign = channels * bits / 8;
        bw.Write(Encoding.ASCII.GetBytes("RIFF"));
        bw.Write(36 + data.Length);
        bw.Write(Encoding.ASCII.GetBytes("WAVE"));
        bw.Write(Encoding.ASCII.GetBytes("fmt "));
        bw.Write(16);
        bw.Write((short)1);
        bw.Write(channels);
        bw.Write(rate);
        bw.Write(rate * blockAlign);
        bw.Write((short)blockAlign);
        bw.Write(bits);
        bw.Write(Encoding.ASCII.GetBytes("data"));
        bw.Write(data.Length);
        bw.Write(data);
    }

    private static string Tag(BinaryReader br) => Encoding.ASCII.GetString(br.ReadBytes(4));
}
