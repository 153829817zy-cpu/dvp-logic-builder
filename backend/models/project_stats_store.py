from datetime import datetime

from models.project_stats import ProjectStatsSnapshot


def _as_iso_utc(value):
    if not value:
        return None
    return value.replace(microsecond=0).isoformat() + 'Z'


def save_latest_project_stats(stats_list: list[dict]) -> dict:
    """整轮统计完成后，原子覆盖最新快照。"""
    now = datetime.utcnow()
    snapshot = ProjectStatsSnapshot.objects(snapshot_key='latest').modify(
        upsert=True,
        new=True,
        set__stats_list=stats_list,
        set__project_total=len(stats_list),
        set__refreshed_at=now,
        set_on_insert__snapshot_key='latest',
    )
    return serialize_project_stats(snapshot)


def get_latest_project_stats() -> dict | None:
    snapshot = ProjectStatsSnapshot.objects(snapshot_key='latest').first()
    return serialize_project_stats(snapshot) if snapshot else None


def serialize_project_stats(snapshot: ProjectStatsSnapshot) -> dict:
    return {
        'stats_list': snapshot.stats_list or [],
        'project_total': snapshot.project_total or len(snapshot.stats_list or []),
        'refreshed_at': _as_iso_utc(snapshot.refreshed_at),
    }
