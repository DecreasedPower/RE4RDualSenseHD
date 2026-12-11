using System.Buffers.Binary;
using NAudio.Wave;

sealed class RearChannels : IWaveProvider
{
    readonly List<(float[] Samples, int Position)> voices = new(8);
    readonly bool isFloat;

    public WaveFormat WaveFormat { get; }

    public RearChannels(WaveFormat format)
    {
        WaveFormat = format;
        using var serialized = new MemoryStream();
        using (var writer = new BinaryWriter(serialized, System.Text.Encoding.UTF8, leaveOpen: true))
            format.Serialize(writer);

        if (format is not WaveFormatExtensible extended || format.Channels != 4 ||
            format.SampleRate != 48000 || serialized.Length < 44 ||
            BinaryPrimitives.ReadUInt32LittleEndian(serialized.GetBuffer().AsSpan(24)) != 0x33)
            throw new InvalidOperationException("Set DualSense speakers to quadraphonic, 48 kHz in Windows.");

        isFloat = format.BitsPerSample == 32 && extended.SubFormat == Subtype(3);
        if (!isFloat && (format.BitsPerSample != 16 || extended.SubFormat != Subtype(1)))
            throw new InvalidOperationException("Expected PCM16 or float32 stereo pairs on the DualSense.");
    }

    static Guid Subtype(int encoding) => new(encoding, 0, 0x10, 0x80, 0, 0, 0xaa, 0, 0x38, 0x9b, 0x71);

    public void Play(float[][] clips)
    {
        lock (voices)
        {
            foreach (var samples in clips)
            {
                if (voices.Count == 8)
                    voices.RemoveAt(0);
                voices.Add((samples, 0));
            }
        }
    }

    public void Stop()
    {
        lock (voices)
            voices.Clear();
    }

    public int Read(byte[] buffer, int offset, int count)
    {
        var block = WaveFormat.BlockAlign;
        count -= count % block;
        var output = buffer.AsSpan(offset, count);
        output.Clear();
        lock (voices)
        {
            for (var frame = 0; frame < count && voices.Count > 0; frame += block)
            {
                float left = 0, right = 0;
                for (var voice = voices.Count - 1; voice >= 0; --voice)
                {
                    var (samples, position) = voices[voice];
                    left += samples[position++];
                    right += samples[position++];
                    if (position == samples.Length)
                        voices.RemoveAt(voice);
                    else
                        voices[voice] = (samples, position);
                }
                // Overlapping full-level shots can exceed the output range.
                left = Math.Clamp(left, -1f, short.MaxValue / 32768f);
                right = Math.Clamp(right, -1f, short.MaxValue / 32768f);
                if (isFloat)
                {
                    BinaryPrimitives.WriteSingleLittleEndian(output[(frame + 8)..], left);
                    BinaryPrimitives.WriteSingleLittleEndian(output[(frame + 12)..], right);
                }
                else
                {
                    BinaryPrimitives.WriteInt16LittleEndian(output[(frame + 4)..], (short)Math.Round(left * 32768));
                    BinaryPrimitives.WriteInt16LittleEndian(output[(frame + 6)..], (short)Math.Round(right * 32768));
                }
            }
        }
        return count;
    }
}
