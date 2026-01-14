import json
from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .utils.scrapers import fmkorea_scraper, theqoo_scraper, ruliweb_scraper
from .utils.sentiment import get_sentiment_analyzer


def index(request):
    """Render the main search page."""
    return render(request, 'analyzer/index.html')


@require_http_methods(["GET", "POST"])
def search(request):
    """
    Handle search requests and return sentiment analysis results.
    
    Accepts keyword parameter and returns JSON with:
    - Sentiment percentages for each site
    - Top 3 most-viewed posts for each site
    """
    # Get keyword from request
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            keyword = data.get('keyword', '').strip()
        except (json.JSONDecodeError, KeyError):
            keyword = request.POST.get('keyword', '').strip()
    else:
        keyword = request.GET.get('keyword', '').strip()
    
    if not keyword:
        return JsonResponse({
            'error': 'Keyword parameter is required'
        }, status=400)
    
    try:
        # Initialize sentiment analyzer
        sentiment_analyzer = get_sentiment_analyzer()
        
        # Scrape posts from all three sites (sequentially for now)
        fmkorea_posts = fmkorea_scraper.scrape(keyword, max_posts=100)
        theqoo_posts = theqoo_scraper.scrape(keyword, max_posts=100)
        ruliweb_posts = ruliweb_scraper.scrape(keyword, max_posts=100)
        
        # Analyze sentiment for each site
        fmkorea_titles = [post.title for post in fmkorea_posts]
        theqoo_titles = [post.title for post in theqoo_posts]
        ruliweb_titles = [post.title for post in ruliweb_posts]
        
        fmkorea_sentiment = sentiment_analyzer.analyze_titles(fmkorea_titles) if fmkorea_titles else {'positive': 50.0, 'negative': 50.0}
        theqoo_sentiment = sentiment_analyzer.analyze_titles(theqoo_titles) if theqoo_titles else {'positive': 50.0, 'negative': 50.0}
        ruliweb_sentiment = sentiment_analyzer.analyze_titles(ruliweb_titles) if ruliweb_titles else {'positive': 50.0, 'negative': 50.0}
        
        # Get top 3 posts by view count for each site
        def get_top_posts(posts, limit=3):
            """Sort posts by view count and return top N."""
            sorted_posts = sorted(posts, key=lambda x: x.view_count, reverse=True)
            return [
                {
                    'title': post.title,
                    'view_count': post.view_count,
                    'url': post.url or ''
                }
                for post in sorted_posts[:limit]
            ]
        
        # Prepare response
        response_data = {
            'keyword': keyword,
            'fmkorea': {
                'sentiment': fmkorea_sentiment,
                'total_posts': len(fmkorea_posts),
                'top_posts': get_top_posts(fmkorea_posts, limit=3)
            },
            'theqoo': {
                'sentiment': theqoo_sentiment,
                'total_posts': len(theqoo_posts),
                'top_posts': get_top_posts(theqoo_posts, limit=3)
            },
            'ruliweb': {
                'sentiment': ruliweb_sentiment,
                'total_posts': len(ruliweb_posts),
                'top_posts': get_top_posts(ruliweb_posts, limit=3)
            }
        }
        
        return JsonResponse(response_data, json_dumps_params={'ensure_ascii': False})
    
    except Exception as e:
        return JsonResponse({
            'error': f'An error occurred: {str(e)}'
        }, status=500)
