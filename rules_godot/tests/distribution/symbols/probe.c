int probe_entry(void)
{
    return 42;
}

int main(void)
{
    return probe_entry() == 42 ? 0 : 1;
}
