"""Engine CPU budgets shared by the target and execution configurations."""

EngineJobsInfo = provider(
    doc = "Parallel job limits for one GodotEngineBuild action.",
    fields = {
        "local": "CPUs for a local-only action.",
        "remote": "CPUs for a remote-capable action, including local fallback.",
    },
)

def _budget(ctx):
    return [EngineJobsInfo(local = ctx.attr.local_jobs, remote = ctx.attr.remote_jobs)]

engine_job_budget = rule(
    implementation = _budget,
    attrs = {
        "local_jobs": attr.int(mandatory = True),
        "remote_jobs": attr.int(mandatory = True),
    },
)

def _host_jobs(rctx):
    if rctx.os.name == "mac os x":
        command = ["/usr/sbin/sysctl", "-n", "hw.logicalcpu"]
    elif rctx.os.name == "linux" and rctx.which("nproc"):
        command = [rctx.which("nproc")]
    else:
        return 1
    result = rctx.execute(command)
    count = result.stdout.strip()
    return max(1, int(count)) if result.return_code == 0 and count.isdigit() else 1

def _limit(rctx, name, default):
    value = rctx.getenv(name)
    if value == None:
        return default
    if not value.isdigit() or int(value, 10) < 1:
        fail("%s must be a positive integer, got %r" % (name, value))
    return int(value, 10)

def _jobs_repository(rctx):
    local = _limit(rctx, "RULES_GODOT_ENGINE_JOBS", None)
    remote = _limit(rctx, "RULES_GODOT_REMOTE_ENGINE_JOBS", 1)

    # A remote action and its local fallback have the same request. Only an
    # explicit local limit may constrain the remote worker's budget.
    rctx.file("BUILD.bazel", """
load("@autoload_rules_godot//engine_support:jobs.bzl", "engine_job_budget")

engine_job_budget(
    name = "jobs",
    local_jobs = %d,
    remote_jobs = %d,
    visibility = ["//visibility:public"],
)
""" % (local or _host_jobs(rctx), min(local, remote) if local else remote))

engine_jobs_repository = repository_rule(
    implementation = _jobs_repository,
    local = True,
    configure = True,
)
