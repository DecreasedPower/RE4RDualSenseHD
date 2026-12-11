sealed class RequestSnapshot
{
    readonly Dictionary<string, long> handled = new(StringComparer.Ordinal);
    string? lastMessage;
    string? token;

    public IEnumerable<string> Read(string? message, string currentToken)
    {
        if (token != currentToken)
        {
            token = currentToken;
            handled.Clear();
            lastMessage = null;
        }
        if (message is null || message == lastMessage || !message.EndsWith('\n'))
            yield break;

        using var lines = new StringReader(message);
        while (lines.ReadLine() is { } line)
        {
            var fields = line.Split(' ');
            if (fields.Length != 3 || fields[0] != token)
                continue;
            var separator = fields[1].LastIndexOf('-');
            if (separator <= 0 || !long.TryParse(fields[1].AsSpan(separator + 1), out var serial))
                continue;
            var sender = fields[1][..separator];
            if (serial <= handled.GetValueOrDefault(sender))
                continue;
            handled[sender] = serial;
            yield return fields[2];
        }
        lastMessage = message;
    }
}
