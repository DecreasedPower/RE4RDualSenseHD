using System.Text.Json;
using System.Text.RegularExpressions;

sealed record WeaponEffect(bool ReplaceLegacy, float[][] Clips)
{
    public int DurationMs => Clips.Max(clip => clip.Length / 2 / 48);
}

static class WeaponBank
{
    sealed record Manifest(Row[] Events);
    sealed record Row(string Command, bool Shot, Clip[] Clips);
    sealed record Clip(string File, int Frames, string Sha256, float Decibels);

    public static Dictionary<string, WeaponEffect> Read(string manifestPath)
    {
        var path = Path.GetFullPath(manifestPath);
        var info = new FileInfo(path);
        if (info.Length is <= 0 or > 1024 * 1024)
            throw new InvalidDataException("Unexpected weapon haptics manifest size.");

        using var source = info.OpenRead();
        var manifest = JsonSerializer.Deserialize<Manifest>(source, new JsonSerializerOptions
        {
            PropertyNameCaseInsensitive = true,
        });
        if (manifest?.Events is not { Length: > 0 and <= 512 })
            throw new InvalidDataException("Invalid weapon haptics event list.");

        var effects = new Dictionary<string, WeaponEffect>(StringComparer.Ordinal);
        foreach (var row in manifest.Events)
        {
            if (row?.Command is null || !Regex.IsMatch(row.Command, @"\A(?:wp[0-9]{4}|event)-[0-9a-f]{8}\z") ||
                (row.Shot && row.Command.StartsWith("event-", StringComparison.Ordinal)) ||
                row.Clips is not { Length: > 0 and <= 8 })
                throw new InvalidDataException("Invalid weapon haptics event.");

            var clips = new float[row.Clips.Length][];
            for (var index = 0; index < clips.Length; index++)
            {
                var clip = row.Clips[index];
                if (clip?.Sha256 is null || !Regex.IsMatch(clip.Sha256, @"\A[0-9a-f]{64}\z") ||
                    clip.File != $"{clip.Sha256}.wav" || clip.Frames is <= 0 or > 48000 * 10 ||
                    !float.IsFinite(clip.Decibels) || clip.Decibels is < -96 or > 12)
                    throw new InvalidDataException($"Invalid clip for {row.Command}.");

                var gain = MathF.Pow(10f, clip.Decibels / 20f);
                clips[index] = ShotWave.ReadPs5(Path.Combine(info.DirectoryName!, clip.File),
                    clip.Frames, clip.Sha256.ToUpperInvariant(), gain);
            }
            if (!effects.TryAdd(row.Command, new WeaponEffect(row.Shot, clips)))
                throw new InvalidDataException($"Duplicate weapon haptics event: {row.Command}");
        }
        return effects;
    }
}
