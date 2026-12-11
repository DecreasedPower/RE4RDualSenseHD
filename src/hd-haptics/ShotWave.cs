using System.Buffers.Binary;
using System.Security.Cryptography;
using NAudio.Wave;

static class ShotWave
{
    const string GameHash = "A1082B154105FAC7CA22668FFC1C99A8BFC9F1B945439276C556EDEA7597A5B7";
    const string ResourceHash = "DC562D19E997149AD8DC42BA302FF14564B212B62FAEA355A4F14F5BABEA2077";
    const string Ps5WaveHash = "443C8B9FA1BD03C31F826A1A6642AC45BF9936429972E0F22AF90317EF9DCD26";

    public static float[] Read(string root, string? ps5Wave)
    {
        using (var executable = File.OpenRead(Path.Combine(root, "re4.exe")))
        {
            if (Convert.ToHexString(SHA256.HashData(executable)) != GameHash)
                throw new InvalidDataException("This build supports Steam build 22377325 only.");
        }

        if (ps5Wave is null)
            return ReadSteam(root);

        return ReadPs5(ps5Wave, 67335, Ps5WaveHash, 1f);
    }

    public static float[] ReadPs5(string path, int frames, string hash, float gain)
    {
        using var source = File.OpenRead(path);
        var ps5 = new byte[44 + frames * 4];
        if (source.Length != ps5.Length)
            throw new InvalidDataException($"Unexpected local PS5 WAVE size: {path}");
        source.ReadExactly(ps5);
        if (Convert.ToHexString(SHA256.HashData(ps5)) != hash)
            throw new InvalidDataException($"The local PS5 WAVE failed verification: {path}");
        using var decoded = new MemoryStream(ps5, writable: false);
        return ReadPcm(decoded, gain);
    }

    static float[] ReadSteam(string root)
    {
        // Verified uncompressed entry e04de949a0a18e8c. Validate its full
        // payload before interpreting the embedded RIFF or playing samples.
        var resource = new byte[269462];
        using (var pak = File.OpenRead(Path.Combine(root, "re_chunk_000.pak")))
        {
            pak.Position = 6907958195;
            pak.ReadExactly(resource);
        }
        if (Convert.ToHexString(SHA256.HashData(resource)) != ResourceHash)
            throw new InvalidDataException("The local wp4000 vibration resource has changed.");

        using var embedded = new MemoryStream(resource, 78, resource.Length - 78, writable: false);
        return ReadPcm(embedded, 0.1f);
    }

    static float[] ReadPcm(Stream source, float gain)
    {
        using var wave = new WaveFileReader(source);
        if (wave.WaveFormat.Encoding != WaveFormatEncoding.Pcm || wave.WaveFormat.Channels != 2 ||
            wave.WaveFormat.SampleRate != 48000 || wave.WaveFormat.BitsPerSample != 16 ||
            wave.Length is <= 0 or > 48000 * 4 * 10 || wave.Length % 4 != 0)
            throw new InvalidDataException("Expected 48 kHz stereo PCM16.");

        var pcm = new byte[wave.Length];
        wave.ReadExactly(pcm);
        var samples = new float[pcm.Length / 2];
        for (var index = 0; index < samples.Length; ++index)
            samples[index] = BinaryPrimitives.ReadInt16LittleEndian(pcm.AsSpan(index * 2)) * (gain / 32768);
        return samples;
    }

    public static Dictionary<string, float[]> ReadReloads(string ps5Wave)
    {
        var folder = Path.GetDirectoryName(Path.GetFullPath(ps5Wave))!;
        // All three matching PC/PS5 event rows specify -6 dB.
        var gain = MathF.Pow(10f, -6f / 20f);
        return new()
        {
            ["reload-pull"] = ReadPs5(Path.Combine(folder, "wp4000-reload-pull-ps5-local.wav"), 25246,
                "489E077413CF7F5B73FA167528CFC940AC5DA3C780465BEB07D717A345266AEF", gain),
            ["reload-set"] = ReadPs5(Path.Combine(folder, "wp4000-reload-set-ps5-local.wav"), 17701,
                "E837831073D2880BD921592876245BB3430656991A64E741CC3B3FB02679BCD3", gain),
            ["reload-slide"] = ReadPs5(Path.Combine(folder, "wp4000-reload-slide-ps5-local.wav"), 15186,
                "922A1752E73FF1F1CBE000194BDFD20C7D3F59E5846095149EBC7AB9B6895134", gain),
        };
    }
}
