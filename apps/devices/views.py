from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404

from apps.plans.models import WorkoutBlock
from engine.exports import FORMATS


@login_required
def download_workout(request, pk, fmt):
    """
    Download a workout file for a device.

    The interval structure comes from the WorkoutBlock's progression score.
    Absolute power targets are computed from the athlete's FTP (defaults to
    250 W if none is set — the reference FTP used throughout the system).

    Formats are looked up in ``engine.exports.FORMATS``.
    """
    export = FORMATS.get(fmt.lower())
    if export is None:
        raise Http404(f"Unknown format: {fmt!r}")

    workout = get_object_or_404(WorkoutBlock, pk=pk)
    data = export.generate(workout, ftp=request.user.ftp or 250)

    response = HttpResponse(data, content_type=export.content_type)
    response["Content-Disposition"] = f'attachment; filename="{workout.slug}{export.extension}"'
    return response
