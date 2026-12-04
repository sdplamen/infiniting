from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, ListView, DetailView, FormView, DeleteView
from auctions.forms import AuctionCreateForm, BidForm, AuctionPaymentForm, DeactivateAuctionForm, AuctionDetailForm, AuctionCommentForm
from auctions.mixins import StaffOrSuperuserRequiredMixin
from auctions.models import Auction, AuctionComment


# Create your views here.
class AuctionListView(ListView):
    model = Auction
    template_name = 'auctions/auction-list.html'
    context_object_name = 'auctions'
    ordering = ['-start_time']
    paginate_by = 5

    def get_queryset(self):
        queryset = (super().get_queryset().filter(is_active=True)
                    .select_related('photo__author__user', 'highest_bidder__photographer'))
        sort_by = self.request.GET.get('sort_by')
        if sort_by == 'rating':
            queryset = queryset.annotate(avg_rating=Avg('photo__ratings__score')).order_by('-avg_rating')
        elif sort_by == 'likes':
            queryset = queryset.annotate(num_likes=Count('photo__likes')).order_by('-num_likes')
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['sort_options'] = ['latest', 'rating', 'likes']
        context['current_sort'] = self.request.GET.get('sort_by', 'latest')
        return context

class AuctionDetailView(DetailView):
    queryset = Auction.objects.select_related('photo__author__user', 'highest_bidder__photographer')
    template_name = 'auctions/auction-details.html'
    context_object_name = 'auction'
    pk_url_kwarg = 'pk'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        auction = self.object
        user = self.request.user

        context['bids'] = auction.bids.select_related('bidder__photographer')
        context['comments'] = auction.comments.select_related('user__photographer')
        context['comment_form'] = AuctionCommentForm()
        context['now'] = timezone.now()

        auction_detail_form = AuctionDetailForm(auction=auction, user=user)
        context['form'] = auction_detail_form

        if auction_detail_form.can_user_bid():
            context['bid_form'] = BidForm(auction=auction, bidder=user)
        else:
            context['bid_form'] = None

        return context

class AuctionCreateView(LoginRequiredMixin, StaffOrSuperuserRequiredMixin, CreateView):
    model = Auction
    form_class = AuctionCreateForm
    template_name = 'auctions/auction-create.html'
    success_url = reverse_lazy('auction-list')

    def get_initial(self):
        # opened from a photo's page: ?photo=<pk> preselects that photo
        initial = super().get_initial()
        photo = self.request.GET.get('photo')
        if photo and photo.isdigit():
            initial['photo'] = int(photo)
        return initial

@login_required
def place_bid(request, pk):
    auction = get_object_or_404(Auction, pk=pk)
    user = request.user

    auction_detail_form = AuctionDetailForm(auction=auction, user=user)
    if not auction_detail_form.can_user_bid():
        messages.error(request, 'Не можете да направите оферта за този аукцион.')
        return redirect('auction-detail', pk=auction.pk)

    if request.method == 'POST':
        form = BidForm(request.POST, auction=auction, bidder=user)
        if form.is_valid():
            bid = form.save(commit=False)
            bid.auction = auction
            bid.bidder = user
            bid.save()
            auction.current_highest_bid = bid.amount
            auction.highest_bidder = user
            auction.save()
            messages.success(request, 'Вашата оферта беше приета успешно!')
            return redirect('auction-detail', pk=auction.pk)
        else:
            context = {
                'auction': auction,
                'bid_form': form,
                'bids': auction.bids.select_related('bidder__photographer'),
                'now': timezone.now(),
                'form': AuctionDetailForm(auction=auction, user=user),
            }
            return render(request, 'auctions/auction-details.html', context)

class AuctionDeactivateView(LoginRequiredMixin, StaffOrSuperuserRequiredMixin, FormView):
    model = Auction
    form_class = DeactivateAuctionForm
    # template_name = 'auctions/auction-deactivate.html'
    success_url = reverse_lazy('auction-list')
    # POST only: opening the URL (a link, a prefetch) must not deactivate anything
    http_method_names = ['post']

    def post(self, request, *args, **kwargs):
        auction = get_object_or_404(self.model, pk=self.kwargs.get('pk'))
        if auction.is_active:
            auction.is_active = False
            auction.save()
            messages.success(request, f"Аукционът '{auction.pk}' е деактивиран.")
        else:
            messages.warning(request, 'Аукционът вече е деактивиран.')
        return self.redirect_to_success_url()

    def redirect_to_success_url(self):
        return redirect(self.success_url)

class AuctionDeleteView(LoginRequiredMixin, StaffOrSuperuserRequiredMixin, DeleteView):
    """Staff may delete an auction (with its bids and comments) until it ends.
    Ended auctions are kept: the winner still has to pay for them."""
    model = Auction
    template_name = 'auctions/auction-delete.html'
    context_object_name = 'auction'
    success_url = reverse_lazy('auction-list')

    def get_queryset(self):
        return super().get_queryset().filter(end_time__gt=timezone.now()).select_related('photo')

    def form_valid(self, form):
        messages.success(self.request, f"Аукционът за '{self.object.photo.caption or 'Снимка'}' беше изтрит.")
        return super().form_valid(form)


class PaymentView(LoginRequiredMixin, FormView):
    model = Auction
    form_class = AuctionPaymentForm
    template_name = 'auctions/auction-payment.html'
    success_url = reverse_lazy('auction-list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        pk = self.kwargs.get('pk')
        auction = {
            'pk': pk,
            'photo': {'caption': 'Аукцион'}
        }
        context['auction'] = auction
        return context

    def form_valid(self, form):
        pk = self.kwargs.get('pk')
        auction = get_object_or_404(Auction, pk=pk)
        winner = auction.highest_bidder

        if self.request.user == winner:
            photographer = winner.photographer

            photo = auction.photo
            photo.author = photographer
            photo.save()

            auction.is_active = False
            auction.save()
            auction.delete()

            messages.success(self.request, f"Поздравления! Вие спечелихте аукциона и сте притежател на тази снимка: {photo.caption}.")
        else:
            messages.error(self.request, 'Вие не спечелихте тази аукцион.')

        return redirect(self.success_url)


@login_required
@require_POST
def add_auction_comment(request, pk):
    auction = get_object_or_404(Auction, pk=pk)
    if not auction.comments_open:
        raise PermissionDenied  # ended or deactivated: comments are read-only
    form = AuctionCommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.user = request.user
        comment.auction = auction
        comment.save()
    return redirect('auction-detail', pk=pk)


@login_required
@require_POST
def delete_auction_comment(request, pk, comment_pk):
    """The comment's writer or staff may delete a comment (auctions are run by staff)."""
    comment = get_object_or_404(AuctionComment, pk=comment_pk, auction_id=pk)
    if not (request.user.is_staff or request.user.id == comment.user_id):
        raise PermissionDenied
    comment.delete()
    return redirect('auction-detail', pk=pk)
