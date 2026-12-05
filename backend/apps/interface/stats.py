"""工作台统计：接口用例数量、调试通过率和最近运行。"""
from datetime import timedelta

from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import InterfaceCaseRunLog, InterfaceTestCase


def _iso(dt) -> str:
    return dt.isoformat() if dt else ''


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def dashboard_stats(request):
    api_total = InterfaceTestCase.objects.count()
    today = timezone.localdate()
    start = today - timedelta(days=25)
    logs = (
        InterfaceCaseRunLog.objects.filter(
            user=request.user,
            ran_at__date__gte=start,
            ran_at__date__lte=today,
            status__in=(InterfaceCaseRunLog.STATUS_PASSED, InterfaceCaseRunLog.STATUS_FAILED),
        ).only('status', 'ran_at')
    )
    day_bucket: dict[str, dict[str, int]] = {}
    for row in logs.iterator(chunk_size=500):
        dt = row.ran_at
        if not dt:
            continue
        d = timezone.localtime(dt).date() if timezone.is_aware(dt) else dt.date()
        key = d.isoformat()
        bucket = day_bucket.setdefault(key, {'passed': 0, 'failed': 0})
        if row.status == InterfaceCaseRunLog.STATUS_PASSED:
            bucket['passed'] += 1
        else:
            bucket['failed'] += 1
    if not day_bucket:
        cases = InterfaceTestCase.objects.filter(
            user=request.user,
            debug_status__in=(
                InterfaceTestCase.DEBUG_STATUS_PASSED,
                InterfaceTestCase.DEBUG_STATUS_FAILED,
            ),
            updated_at__date__gte=start,
            updated_at__date__lte=today,
        ).only('debug_status', 'updated_at')
        for row in cases.iterator(chunk_size=500):
            dt = row.updated_at
            if not dt:
                continue
            d = timezone.localtime(dt).date() if timezone.is_aware(dt) else dt.date()
            key = d.isoformat()
            bucket = day_bucket.setdefault(key, {'passed': 0, 'failed': 0})
            if row.debug_status == InterfaceTestCase.DEBUG_STATUS_PASSED:
                bucket['passed'] += 1
            else:
                bucket['failed'] += 1
    trend = []
    latest_day_key = ''
    for i in range(26):
        d = start + timedelta(days=i)
        key = d.isoformat()
        bucket = day_bucket.get(key) or {'passed': 0, 'failed': 0}
        total = int(bucket['passed']) + int(bucket['failed'])
        rate_pct = round((bucket['passed'] / total) * 100, 1) if total else 0.0
        trend.append({
            'date': key,
            'rate': round(rate_pct / 100.0, 4),
            'passed': int(bucket['passed']),
            'failed': int(bucket['failed']),
            'total': total,
        })
        if total > 0:
            latest_day_key = key
    passed_n = 0
    total_n = 0
    rate = 0.0
    if latest_day_key:
        day_stat = next((x for x in trend if x['date'] == latest_day_key), None)
        if day_stat:
            passed_n = int(day_stat['passed'])
            total_n = int(day_stat['total'])
            rate = round(float(day_stat['rate']) * 100, 1)
    recent = []
    for row in (
        InterfaceCaseRunLog.objects.filter(user=request.user)
        .select_related('case')
        .order_by('-id')[:10]
    ):
        if row.case_id and row.case:
            title = row.case.title or f'用例 #{row.case_id}'
        else:
            title = f'用例 #{row.case_id_snapshot or row.id}'
        recent.append({
            'id': f'api-{row.id}',
            'name': title,
            'module': 'api',
            'status': row.status or '',
            'pass_rate': 100.0 if row.status == InterfaceCaseRunLog.STATUS_PASSED else 0.0,
            'created_at': _iso(row.ran_at),
        })
    return Response({
        'api_tests': {'total': api_total},
        'pass_rate': {
            'rate': rate,
            'passed': passed_n,
            'total': total_n,
            'trend': trend,
            'source': 'interface_auto',
        },
        'recent_runs': recent,
    })
