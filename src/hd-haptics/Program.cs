using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using NAudio.CoreAudioApi;
using NAudio.Wave;

if (args.Length is < 2 or > 5 || args[0] is not ("probe" or "probe-mode" or "run") ||
    (args.Length == 4 && args[3] != "--reload") || (args.Length == 5 && args[3] != "--arsenal"))
{
    Console.Error.WriteLine("Usage: RE4.DualSenseHD probe|probe-mode|run <folder containing re4.exe> [local PS5 shot WAV [--reload | --arsenal <manifest>]]");
    return 2;
}

try
{
    var root = Path.TrimEndingDirectorySeparator(Path.GetFullPath(args[1]));
    var ps5Wave = args.Length >= 3 ? args[2] : null;
    var shot = ShotWave.Read(root, ps5Wave);
    Console.WriteLine(ps5Wave is null
        ? "SG-09 R: Steam resource, test gain 0.1."
        : "SG-09 R: verified PS5 resource, unity gain (1.0).");
    var arsenal = args.Length == 5;
    var reload = args.Length >= 4;
    var effects = arsenal ? WeaponBank.Read(args[4]) : new Dictionary<string, WeaponEffect>();
    var catalog = string.Join('\n', effects.Keys) + "\n";
    if (arsenal)
        Console.WriteLine($"Verified PS5 haptics bank: {effects.Count} events.");
    if (reload)
    {
        foreach (var (name, samples) in ShotWave.ReadReloads(ps5Wave!))
            effects.Add(name, new WeaponEffect(false, [samples]));
        Console.WriteLine("SG-09 R: three verified PS5 reload resources (-6 dB).");
    }
    effects.Add("shot", new WeaponEffect(false, [shot]));
    using var enumerator = new MMDeviceEnumerator();
    var endpoints = enumerator.EnumerateAudioEndPoints(DataFlow.Render, DeviceState.Active)
        .Where(endpoint => endpoint.FriendlyName.Contains("DualSense", StringComparison.OrdinalIgnoreCase)).ToArray();
    if (endpoints.Length != 1)
        throw new InvalidOperationException("Connect exactly one active DualSense USB audio endpoint.");

    using var device = endpoints[0];
    foreach (var role in new[] { Role.Console, Role.Multimedia })
    {
        using var defaultEndpoint = enumerator.GetDefaultAudioEndpoint(DataFlow.Render, role);
        if (defaultEndpoint.ID == device.ID)
            throw new InvalidOperationException("Select your headphones as the Windows playback default.");
    }
    using var client = device.AudioClient;
    var mix = client.MixFormat;
    var audio = new RearChannels(mix);
    if (!client.IsFormatSupported(AudioClientShareMode.Shared, mix))
        throw new InvalidOperationException("DualSense format is unavailable in shared mode.");
    Console.WriteLine($"{device.FriendlyName}: {mix}, {shot.Length / 2} source frames, rear channels only");
    if (args[0] == "probe")
        return 0;

    var game = Process.GetProcessesByName("re4").SingleOrDefault(process =>
        string.Equals(process.MainModule?.FileName, Path.Combine(root, "re4.exe"), StringComparison.OrdinalIgnoreCase));
    if (game is null)
        throw new InvalidOperationException("Start RE4 from the selected folder first.");
    using var runningGame = game;
    Console.WriteLine("Waiting for the REFramework HD mode plugin...");
    using var bridge = ModeBridge.WaitForGame(game, arsenal);
    Console.WriteLine("HD mode bridge validated: synchronous DualSense HID reports are available.");
    if (args[0] == "probe-mode")
        return 0;

    var folder = Path.Combine(root, "reframework", "data", "re4-dualsense-hd");
    var lockId = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(folder.ToUpperInvariant())));
    using var exclusive = new Mutex(true, $"Local\\RE4DualSenseHD-{lockId}", out var created);
    if (!created)
        throw new InvalidOperationException("The HD helper is already running for this game folder.");

    Directory.CreateDirectory(folder);
    var ready = Path.Combine(folder, "ready.txt");
    var staging = Path.Combine(folder, "ready.new");
    var request = Path.Combine(folder, "request.txt");
    var catalogPath = Path.Combine(folder, "weapon-catalog.txt");
    var token = Guid.NewGuid().ToString("N");
    using var cancellation = new CancellationTokenSource();
    Console.CancelKeyPress += (_, e) => { e.Cancel = true; cancellation.Cancel(); };
    using var renderer = new WasapiOut(device, AudioClientShareMode.Shared, true, 30);
    using var stopped = new ManualResetEventSlim();
    Exception? playbackError = null;
    renderer.PlaybackStopped += (_, result) => { playbackError = result.Exception; stopped.Set(); };
    renderer.Init(audio);
    renderer.Play();
    try
    {
        if (arsenal)
            File.WriteAllText(catalogPath, catalog);

        var clock = Stopwatch.StartNew();
        long nextHeartbeat = 0;
        var available = true;
        var requests = new RequestSnapshot();
        while (!game.HasExited && !cancellation.IsCancellationRequested)
        {
            if (stopped.IsSet)
                throw new InvalidOperationException("DualSense playback stopped.", playbackError);

            if (clock.ElapsedMilliseconds >= nextHeartbeat)
            {
                var live = bridge.Ready;
                if (live != available)
                {
                    if (live)
                    {
                        token = Guid.NewGuid().ToString("N");
                        Console.WriteLine("DualSense reports resumed; HD replacement available.");
                    }
                    else
                    {
                        audio.Stop();
                        bridge.Stop();
                        Console.WriteLine("DualSense reports paused; keeping ordinary game vibration.");
                    }
                    available = live;
                }
                var capability = arsenal ? " arsenal" : reload ? " reload" : "";
                var heartbeat = available ? $"{token} {DateTimeOffset.UtcNow.ToUnixTimeSeconds()}{capability}\n" : "offline\n";
                File.WriteAllText(staging, heartbeat);
                try
                {
                    File.Move(staging, ready, overwrite: true);
                }
                catch (IOException) when (File.Exists(ready))
                {
                    // Lua may be reading ready.txt. Retry the publication next time.
                }
                nextHeartbeat = clock.ElapsedMilliseconds + 250;
            }

            var message = available ? ReadRequest(request) : null;
            foreach (var command in requests.Read(message, token))
            {
                if (effects.TryGetValue(command, out var effect))
                {
                    // Allow the original waveform and the WASAPI buffer to drain.
                    bridge.PlayFor(effect.DurationMs + 100, effect.ReplaceLegacy);
                    audio.Play(effect.Clips);
                    var label = command is "shot" or "reload-pull" or "reload-set" or "reload-slide"
                        ? $"wp4000 {command}" : command;
                    Console.WriteLine($"{label} accepted");
                }
                else if (command == "stop")
                {
                    audio.Stop();
                    bridge.Stop();
                }
            }
            Thread.Sleep(4);
        }
    }
    finally
    {
        audio.Stop();
        bridge.Stop();
        renderer.Stop();
        stopped.Wait(TimeSpan.FromSeconds(1));
        File.Delete(ready);
        File.Delete(staging);
        if (arsenal)
            File.Delete(catalogPath);
    }
    return 0;
}
catch (Exception error)
{
    Console.Error.WriteLine(error.Message);
    return 1;
}

static string? ReadRequest(string path)
{
    try
    {
        using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
        if (file.Length is <= 0 or > 4096)
            return null;
        using var reader = new StreamReader(file);
        return reader.ReadToEnd();
    }
    catch (IOException)
    {
        // Absent, or a shot is currently being written by the game.
        return null;
    }
}
