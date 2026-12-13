"""
Owner pages for plans, members, memberships, payments and the expiring list
(PRD O1-O4, O6, O9).

memberships uses function-based views, like gyms: each page is one form or
one list. Every view gets `gym` from @owner_required and looks things up
*inside* that gym, so an id from another gym in the URL is a 404.
"""

from django.contrib import messages
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.permissions import owner_activity, owner_required
from core.templatetags.money import inr
from gyms import services as gym_services
from gyms.models import GymRole
from training import services as training_services
from training.forms import TrainerPickForm

from . import services
from .forms import MembershipDatesForm, MembershipForm, PaymentForm, PlanForm
from .models import Membership, Status

# --- Plans (O1) ---------------------------------------------------------------------------


@owner_required
def plans(request, gym):
    form = PlanForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        plan = form.save(commit=False)
        plan.gym = gym
        plan.save()
        messages.success(request, f"Plan “{plan.name}” added.")
        return redirect("memberships:plans")
    return render(
        request, "memberships/plans.html", {"gym": gym, "form": form, "plans": services.plans(gym)}
    )


@owner_required
def plan_edit(request, gym, plan_id):
    plan = get_object_or_404(services.plans(gym), pk=plan_id)
    form = PlanForm(request.POST or None, instance=plan)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Plan “{plan.name}” saved. Memberships already made keep their dates and price.")
        return redirect("memberships:plans")
    return render(request, "memberships/plan_edit.html", {"gym": gym, "form": form, "plan": plan})


@require_POST
@owner_required
def plan_archive(request, gym, plan_id):
    plan = get_object_or_404(services.plans(gym), pk=plan_id)
    archived = request.POST.get("archived") == "1"
    services.set_plan_archived(plan, archived)
    if archived:
        messages.success(request, f"“{plan.name}” archived. It can't be picked for new memberships.")
    else:
        messages.success(request, f"“{plan.name}” is back in use.")
    return redirect("memberships:plans")


# --- Members (O9) -----------------------------------------------------------------------------

STATUS_FILTERS = {
    Status.ACTIVE.value: "Active",
    Status.EXPIRING.value: "Expiring this week",
    Status.EXPIRED.value: "Expired",
    services.NO_MEMBERSHIP: "No membership",
}


@owner_required
def member_list(request, gym):
    query = request.GET.get("q", "")
    status = request.GET.get("status", "")
    if status not in STATUS_FILTERS:
        status = ""
    # Only one of this gym's trainers can be picked; anything else is ignored.
    trainer = training_services.gym_trainers(gym).filter(pk=request.GET.get("trainer") or None).first()
    return render(
        request,
        "memberships/member_list.html",
        {
            "gym": gym,
            "rows": services.member_rows(gym, query=query, status=status, trainer=trainer),
            "trainer": trainer,
            "query": query,
            "status": status,
            "status_label": STATUS_FILTERS.get(status, "") or (f"{trainer.name}'s clients" if trainer else ""),
        },
    )


def _member(gym, user_id):
    """An active member of this gym, or 404."""
    return get_object_or_404(services.members(gym), pk=user_id)


@owner_required
def member_detail(request, gym, user_id):
    person = _member(gym, user_id)
    trainer = training_services.current_trainer(person, gym)
    return render(
        request,
        "memberships/member_detail.html",
        {
            "gym": gym,
            "person": person,
            "row": services.MemberRow(user=person, current_end=person.current_end),
            # O9: only the last workout date and sessions this week.
            "activity": owner_activity(gym).get(person.pk),
            "memberships": services.memberships_of(person, gym),
            "trainer": trainer,
            "trainer_form": TrainerPickForm(
                trainers=training_services.gym_trainers(gym), initial={"trainer": trainer}
            ),
        },
    )


@require_POST
@owner_required
def member_trainer(request, gym, user_id):
    """O7: assign or change a member's trainer. Takes effect at once."""
    person = _member(gym, user_id)
    form = TrainerPickForm(request.POST, trainers=training_services.gym_trainers(gym))
    if form.is_valid():
        trainer = form.cleaned_data["trainer"]
        training_services.assign_trainer(person, gym, trainer)
        if trainer:
            messages.success(request, f"{trainer.name} now trains {person.get_short_name()}.")
        else:
            messages.success(request, f"{person.get_short_name()} has no trainer now.")
    else:
        messages.error(request, "Pick one of your trainers.")
    return redirect("memberships:member", user_id=person.pk)


@owner_required
def member_remove(request, gym, user_id):
    """
    PRD section 7: the owner ends a member's role ("member leaves the gym").
    GET asks to confirm, POST does it. Their trainer and the owner lose
    workout access at once; the gym keeps the membership and payment records.
    """
    person = _member(gym, user_id)
    if request.method == "POST":
        role = GymRole.objects.get(user=person, gym=gym, role=GymRole.Role.MEMBER, status=GymRole.Status.ACTIVE)
        gym_services.end_member_role(role)
        messages.success(request, f"{person.name} is no longer a member of {gym.name}.")
        return redirect("memberships:members")
    return render(request, "memberships/member_remove.html", {"person": person, "gym": gym})


@owner_required
def membership_new(request, gym, user_id):
    """Add a membership, or renew (O3) when the member already has one."""
    person = _member(gym, user_id)
    current = services.current_membership(person, gym)
    open_plans = services.open_plans(gym)

    initial = {"start_date": services.renewal_start(person, gym)}
    if current and not current.plan.archived:
        initial["plan"] = current.plan  # renewing usually means "same plan again"
    form = MembershipForm(request.POST or None, plans=open_plans, initial=initial)

    if request.method == "POST" and form.is_valid():
        membership = services.create_membership(person, gym, **form.cleaned_data)
        messages.success(request, "Membership added. Record the payment below when it's paid.")
        return redirect("memberships:membership", membership_id=membership.pk)

    return render(
        request,
        "memberships/membership_new.html",
        {"gym": gym, "person": person, "form": form, "renewing": current is not None,
         "has_plans": open_plans.exists()},
    )


# --- One membership: dates and payments (O2, O4) --------------------------------------------


@owner_required
def membership_detail(request, gym, membership_id):
    membership = get_object_or_404(
        Membership.objects.filter(gym=gym).select_related("user", "plan"), pk=membership_id
    )
    # Two small forms on one page; the hidden "form" field says which was sent.
    sent = request.POST.get("form") if request.method == "POST" else None
    dates_form = MembershipDatesForm(
        request.POST if sent == "dates" else None, instance=membership, prefix="dates"
    )
    payment_form = PaymentForm(
        request.POST if sent == "payment" else None,
        prefix="payment",
        initial={"amount": services.balance(membership) or None},
    )

    if sent == "dates" and dates_form.is_valid():
        dates_form.save()
        messages.success(request, "Dates saved.")
        return redirect("memberships:membership", membership_id=membership.pk)
    if sent == "payment" and payment_form.is_valid():
        services.record_payment(membership, **payment_form.cleaned_data)
        messages.success(request, f"Payment of {inr(payment_form.cleaned_data['amount'])} recorded.")
        return redirect("memberships:membership", membership_id=membership.pk)

    return render(
        request,
        "memberships/membership_detail.html",
        {
            "gym": gym,
            "membership": membership,
            "paid": services.paid_total(membership),
            "balance": services.balance(membership),
            "payments": membership.payments.all(),
            "dates_form": dates_form,
            "payment_form": payment_form,
            "is_member": services.members(gym).filter(pk=membership.user_id).exists(),
        },
    )


# --- Expiring list (O6) ---------------------------------------------------------------------


@owner_required
def expiring(request, gym):
    return render(
        request, "memberships/expiring.html", {"gym": gym, "rows": services.expiring_list(gym)}
    )


@require_POST
@owner_required
def nudge(request, gym, membership_id):
    """
    The WhatsApp button: count the tap (S3), then open WhatsApp with the
    member's number and a renewal message. Only current members of this gym
    can be nudged; nothing is sent until the owner presses send in WhatsApp.
    """
    membership = get_object_or_404(
        Membership.objects.filter(gym=gym, user__in=services.members(gym)), pk=membership_id
    )
    url = services.whatsapp_url(membership)
    if url is None:
        messages.error(request, f"{membership.user.name} has no phone number saved.")
        return redirect("memberships:expiring")
    services.record_nudge(membership, request.user)
    # redirect() only allows http(s) by default; wa.me is https and the URL
    # is built here from the member's own phone, never from the request.
    return HttpResponseRedirect(url)
