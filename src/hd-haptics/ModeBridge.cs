using System.Diagnostics;
using System.IO.MemoryMappedFiles;

sealed class ModeBridge : IDisposable
{
    const long LastReportOffset = 0;
    const long LeaseOffset = sizeof(long);
    const long ShotLeaseOffset = 2 * sizeof(long);
    const long VersionOffset = 3 * sizeof(long);
    const long ShotModeVersion = 2;
    readonly MemoryMappedFile mapping;
    readonly MemoryMappedViewAccessor state;
    readonly bool shotMode;

    ModeBridge(MemoryMappedFile mapping, bool shotMode)
    {
        this.mapping = mapping;
        this.shotMode = shotMode;
        try
        {
            state = mapping.CreateViewAccessor(0, (shotMode ? 4 : 2) * sizeof(long), MemoryMappedFileAccess.ReadWrite);
            if (shotMode && state.ReadInt64(VersionOffset) != ShotModeVersion)
            {
                state.Dispose();
                throw new InvalidOperationException("The weapon bank requires the updated HD mode plugin.");
            }
        }
        catch
        {
            mapping.Dispose();
            throw;
        }
    }

    public bool Ready
    {
        get
        {
            var lastReport = state.ReadInt64(LastReportOffset);
            var age = Environment.TickCount64 - lastReport;
            return lastReport != 0 && age is >= 0 and < 500;
        }
    }

    public static ModeBridge WaitForGame(Process game, bool shotMode)
    {
        var deadline = Stopwatch.StartNew();
        ModeBridge? opened = null;
        try
        {
            while (!game.HasExited && deadline.Elapsed < TimeSpan.FromSeconds(55))
            {
                if (opened is null)
                {
                    try
                    {
                        opened = new ModeBridge(MemoryMappedFile.OpenExisting($"Local\\RE4DualSenseHD-{game.Id}"), shotMode);
                    }
                    catch (FileNotFoundException)
                    {
                        // The plugin may not have loaded yet.
                    }
                }
                if (opened is { Ready: true })
                {
                    var ready = opened;
                    opened = null;
                    return ready;
                }
                Thread.Sleep(100);
            }
        }
        finally
        {
            opened?.Dispose();
        }
        throw new InvalidOperationException("The HD mode plugin did not observe a supported DualSense report. Check re2_framework_log.txt.");
    }

    public void PlayFor(int milliseconds, bool replaceLegacy = false)
    {
        var until = Environment.TickCount64 + milliseconds;
        if (until > state.ReadInt64(LeaseOffset))
            state.Write(LeaseOffset, until);
        if (replaceLegacy && until > state.ReadInt64(ShotLeaseOffset))
            state.Write(ShotLeaseOffset, until);
    }

    public void Stop()
    {
        if (shotMode)
            state.Write(ShotLeaseOffset, 0L);
        state.Write(LeaseOffset, 0L);
    }

    public void Dispose()
    {
        state.Dispose();
        mapping.Dispose();
    }
}
