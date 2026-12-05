# autoload_gdunit end-to-end tests

These tests exercise the public `gdunit_test` API with a stock editor and verify the
runtime content boundary with `godot_pack`.

## gdunit_suites

The three named passing suites include a generated suite. Their sorted paths determine
the round-robin split. Helper scripts and sidecars live in the same Content target. The
tests also cover a failing suite, a suite without cases, an all-skipped suite and a suite
that leaves an orphan node.

## strict_warnings

The project treats every GDScript warning as an error, including those in the adapter's
main script. The project excludes the third-party GdUnit4 script directory from these
warning settings.
