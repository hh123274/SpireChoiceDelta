namespace SpireChoiceDelta;

internal static class PreviewBatches
{
    internal const int Size=6;

    // A work call must close its temporary-model lifetime before returning.
    // Both successful batches and failed batches yield before more work; an
    // incompatible template falls back to one item per subsequent step.
    internal static IEnumerable<int> Steps<T>(IEnumerable<T> source,int size,Action<T[]> work,Action<T,Exception> failed)
    {
        foreach(var batch in source.Chunk(size))
        {
            bool retry=false;
            try { work(batch); }
            catch { retry=true; }
            yield return 0;
            if(!retry)continue;
            foreach(var item in batch)
            {
                try { work(new[]{item}); }
                catch(Exception error) { failed(item,error); }
                yield return 0;
            }
        }
    }
}
