"""
Scraper classes for Korean web communities.
Handles scraping post titles and view counts from Fmkorea, Theqoo, and Ruliweb.
"""
import re
from urllib.parse import urljoin, quote
from typing import List, Optional
from dataclasses import dataclass

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
from bs4 import BeautifulSoup


@dataclass
class Post:
    """Represents a post with title and view count."""
    title: str
    view_count: int
    url: Optional[str] = None


class BaseScraper:
    """Base class for all scrapers."""
    
    def __init__(self):
        self.base_url = ""
        self.timeout = 45000  # 45 seconds (increased for slow loading)
    
    def get_search_url(self, keyword: str) -> str:
        """Generate the search URL for the given keyword."""
        raise NotImplementedError
    
    def parse_posts(self, html: str, base_url: str) -> List[Post]:
        """Parse HTML and extract post titles and view counts."""
        raise NotImplementedError
    
    def _parse_view_count(self, text: str) -> int:
        """Parse view count from text, handling Korean number formats."""
        if not text:
            return 0
        # Remove commas and whitespace
        text = text.strip().replace(',', '').replace(' ', '')
        # Extract numbers
        numbers = re.findall(r'\d+', text)
        if numbers:
            try:
                return int(numbers[0])
            except ValueError:
                return 0
        return 0
    
    def _create_browser_context(self, browser, extra_headers=None, cookies=None):
        """
        Create a browser context with anti-bot settings.
        
        Args:
            browser: Browser instance from playwright
            extra_headers: Optional additional headers (dict)
            cookies: Optional cookies (list of dicts)
        """
        # Modern, realistic User-Agent for Chrome on Windows 11
        user_agent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        
        headers = {
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Sec-Fetch-User': '?1',
            'Cache-Control': 'max-age=0',
        }
        
        if extra_headers:
            headers.update(extra_headers)
        
        context = browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent=user_agent,
            locale='ko-KR',
            timezone_id='Asia/Seoul',
            extra_http_headers=headers,
            ignore_https_errors=False,
        )
        
        if cookies:
            context.add_cookies(cookies)
        
        return context


class FmkoreaScraper(BaseScraper):
    """Scraper for Fmkorea (https://www.fmkorea.com) - uses internal search."""
    
    def __init__(self):
        super().__init__()
        self.base_url = "https://www.fmkorea.com"
    
    def get_search_url(self, keyword: str) -> str:
        encoded_keyword = quote(keyword, safe='')
        return f"{self.base_url}/search.php?mid=home&search_target=title_content&search_keyword={encoded_keyword}"
    
    def scrape(self, keyword: str, max_posts: int = 100) -> List[Post]:
        url = self.get_search_url(keyword)
        posts = []
        
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=False, # 브라우저 뜨는 거 직접 확인
                    args=['--disable-blink-features=AutomationControlled']
                )
                context = self._create_browser_context(browser)
                page = context.new_page()
                
                try:
                    # 1. 'networkidle'은 모든 광고/이미지가 뜰 때까지 기다리므로 위험합니다.
                    # 'commit' 또는 'domcontentloaded'로 변경하여 페이지 이동 직후 바로 제어권을 가져옵니다.
                    print(f"[Fmkorea] Connecting to: {url}")
                    page.goto(url, wait_until='commit', timeout=self.timeout)
                    
                    # 2. 안티봇 체크(Cloudflare) 통과를 위해 무조건 5초 대기
                    print("[Fmkorea] Waiting for anti-bot check or page load...")
                    page.wait_for_timeout(7000) 
                    
                    # 3. 실제 게시글 제목 요소(span.ellipsis-target)가 뜰 때까지 기다림
                    print("[Fmkorea] Waiting for content elements...")
                    try:
                        # span.ellipsis-target이 나타날 때까지 최대 15초 대기
                        page.wait_for_selector('span.ellipsis-target', timeout=15000, state='attached')
                        print("[Fmkorea] Content loaded successfully.")
                    except:
                        # 만약 span을 못 찾으면 li라도 있는지 확인
                        print("[Fmkorea] Target span not found, checking for list items...")
                        try:
                            page.wait_for_selector('ul.light_bullet li', timeout=5000)
                        except:
                            print("[Fmkorea] Still no items found. Attempting to parse anyway...")

                    # 렌더링을 위한 아주 짧은 추가 대기
                    page.wait_for_timeout(1000)

                    html = page.content()
                    posts = self.parse_posts(html, self.base_url)
                    posts = posts[:max_posts]
                    print(f"[Fmkorea] Scraped {len(posts)} posts.")
                    
                except Exception as e:
                    print(f"[Fmkorea] Scraping failed: {e}")
                finally:
                    browser.close()
        except Exception as e:
            print(f"[Fmkorea] Browser error: {e}")
        
        return posts
    
    def parse_posts(self, html: str, base_url: str) -> List[Post]:
        posts = []
        soup = BeautifulSoup(html, 'lxml')
        
        # 1. 먼저 모든 리스트 아이템(li)을 가져옵니다.
        rows = soup.select('ul.light_bullet > li')
        
        # 만약 li가 안 잡힌다면 클래스 없이 ul 아래의 모든 li 시도
        if not rows:
            rows = soup.select('ul li')

        for row in rows:
            try:
                # 2. 제목 요소 찾기 (우선순위별)
                # 우선순위 1: span.ellipsis-target
                # 우선순위 2: a.hx
                # 우선순위 3: li 안의 첫 번째 a 태그
                title_span = row.select_one('span.ellipsis-target')
                title_link = row.select_one('a.hx') or row.select_one('a')
                
                if not title_link: continue

                # 텍스트 추출
                if title_span:
                    raw_title = title_span.get_text(strip=True)
                else:
                    raw_title = title_link.get_text(strip=True)

                if not raw_title or len(raw_title) < 2: continue

                # 제목에서 댓글 수 [10] 등 제거
                title = re.sub(r'\[\d+\]$', '', raw_title).strip()
                
                # 3. 링크 추출
                href = title_link.get('href', '')
                if not href: continue
                url = urljoin(base_url, href)
                
                # 도메인 필터링 (에펨코리아 내부 게시물만)
                if 'fmkorea.com' not in url and not href.startswith('/'):
                    continue

                # 4. 조회수 추출 (텍스트 기반 검색)
                row_text = row.get_text()
                view_count = 0
                
                # '조회' 단어 뒤의 숫자 추출 시도
                view_match = re.search(r'조회\s*[:\s]*([\d,]+)', row_text)
                if view_match:
                    view_count = self._parse_view_count(view_match.group(1))
                else:
                    # '조회'라는 글자가 없으면 숫자 중 가장 큰 숫자를 조회수로 가정 (보통 추천수보다 큼)
                    nums = re.findall(r'[\d,]+', row_text.replace(raw_title, ""))
                    if nums:
                        counts = [self._parse_view_count(n) for n in nums]
                        view_count = max(counts) if counts else 0

                # 5. 유효성 검사 및 게시판 링크 필터링
                if title and url:
                    # 게시판 바로가기 링크(숫자 ID가 없는 링크)는 제외합니다.
                    # 에펨코리아 게시물은 보통 /숫자 또는 /판이름/숫자 형태입니다.
                    has_post_id = any(char.isdigit() for char in url.split('/')[-1])
                    
                    # 특정 게시판 메인 주소 형태(숫자 없이 문자만 있는 경우) 필터링
                    is_board_link = url.endswith('free') or url.endswith('news')
                    
                    if has_post_id and not is_board_link:
                        posts.append(Post(title=title, view_count=view_count, url=url))
                        # print(f"[Fmkorea] Valid Post: {title[:20]}... ({url})")
                    
            except Exception as e:
                continue
        
        # 중복 제거 (URL 기준)
        seen_urls = set()
        unique_posts = []
        for p in posts:
            if p.url not in seen_urls:
                unique_posts.append(p)
                seen_urls.add(p.url)
        
        return unique_posts


class TheqooScraper(BaseScraper):
    """Scraper for Theqoo (https://theqoo.net)."""
    
    def __init__(self):
        super().__init__()
        self.base_url = "https://theqoo.net"
    
    def get_search_url(self, keyword: str) -> str:
        encoded_keyword = quote(keyword, safe='')
        return f"{self.base_url}/index.php?mid=total&search_target=title_content&search_keyword={encoded_keyword}"
    
    def scrape(self, keyword: str, max_posts: int = 100) -> List[Post]:
        """
        Scrape posts from Theqoo using Playwright with special headers.
        
        Args:
            keyword: Search keyword
            max_posts: Maximum number of posts to retrieve
            
        Returns:
            List of Post objects
        """
        url = self.get_search_url(keyword)
        posts = []
        
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=False,  # Set to False for testing
                    args=[
                        '--disable-blink-features=AutomationControlled',
                        '--disable-dev-shm-usage',
                        '--no-sandbox',
                    ]
                )
                
                # Add Referer header for Theqoo
                extra_headers = {
                    'Referer': self.base_url,
                }
                
                context = self._create_browser_context(browser, extra_headers=extra_headers)
                page = context.new_page()
                
                try:
                    # Navigate to the page
                    page.goto(url, wait_until='domcontentloaded', timeout=self.timeout)
                    
                    # Wait for network to be idle
                    page.wait_for_load_state('networkidle', timeout=20000)
                    
                    # Wait for search results with increased timeout
                    try:
                        page.wait_for_selector('table.board_list tbody tr', timeout=15000)
                    except PlaywrightTimeoutError:
                        try:
                            page.wait_for_selector('table.bd_lst tbody tr', timeout=5000)
                        except PlaywrightTimeoutError:
                            page.wait_for_timeout(3000)
                    
                    # Additional wait for JavaScript rendering
                    page.wait_for_timeout(2000)
                    
                    html = page.content()
                    posts = self.parse_posts(html, self.base_url)
                    
                    # Limit to max_posts
                    posts = posts[:max_posts]
                    
                except PlaywrightTimeoutError:
                    print(f"Timeout while loading {url}")
                except Exception as e:
                    print(f"Error scraping {url}: {e}")
                finally:
                    browser.close()
        except Exception as e:
            print(f"Error initializing browser: {e}")
        
        return posts
    
    def parse_posts(self, html: str, base_url: str) -> List[Post]:
        """Parse Theqoo search results."""
        posts = []
        soup = BeautifulSoup(html, 'lxml')
        
        # Common selectors for Theqoo search results
        selectors = [
            'table.board_list tbody tr',
            'table.bd_lst tbody tr',
            '.list_table tbody tr',
            'tbody tr',
        ]
        
        rows = []
        for selector in selectors:
            rows = soup.select(selector)
            # Filter out header rows
            rows = [r for r in rows if r.select_one('td')]
            if rows:
                break
        
        for row in rows:
            try:
                # Extract title and link
                title_elem = row.select_one('td.title a, td.subject a, .title a, a.title, td a')
                if not title_elem:
                    continue
                
                title = title_elem.get_text(strip=True)
                if not title or title in ['제목', 'Title']:  # Skip header
                    continue
                
                href = title_elem.get('href', '')
                if href:
                    if href.startswith('http'):
                        url = href
                    else:
                        url = urljoin(base_url, href)
                else:
                    url = None
                
                # Extract view count
                view_elem = row.select_one('td.view, td.hit, .view_count, td.m_no')
                view_count = 0
                if view_elem:
                    view_text = view_elem.get_text(strip=True)
                    view_count = self._parse_view_count(view_text)
                
                posts.append(Post(title=title, view_count=view_count, url=url))
            except Exception as e:
                continue
        
        return posts


class RuliwebScraper(BaseScraper):
    """Scraper for Ruliweb (https://ruliweb.com)."""
    
    def __init__(self):
        super().__init__()
        self.base_url = "https://ruliweb.com"
    
    def get_search_url(self, keyword: str) -> str:
        encoded_keyword = quote(keyword, safe='')
        return f"{self.base_url}/search?q={encoded_keyword}"
    
    def scrape(self, keyword: str, max_posts: int = 100) -> List[Post]:
        """
        Scrape posts from Ruliweb using Playwright.
        
        Args:
            keyword: Search keyword
            max_posts: Maximum number of posts to retrieve
            
        Returns:
            List of Post objects
        """
        url = self.get_search_url(keyword)
        posts = []
        
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=False,  # Set to False for testing
                    args=[
                        '--disable-blink-features=AutomationControlled',
                        '--disable-dev-shm-usage',
                        '--no-sandbox',
                    ]
                )
                context = self._create_browser_context(browser)
                page = context.new_page()
                
                try:
                    # Navigate to the page
                    page.goto(url, wait_until='domcontentloaded', timeout=self.timeout)
                    
                    # Wait for network to be idle
                    page.wait_for_load_state('networkidle', timeout=20000)
                    
                    # Wait for search results with increased timeout
                    try:
                        page.wait_for_selector('div.search_result_title', timeout=15000)
                    except PlaywrightTimeoutError:
                        try:
                            page.wait_for_selector('.search_result_list .search_result_item', timeout=5000)
                        except PlaywrightTimeoutError:
                            page.wait_for_timeout(3000)
                    
                    # Additional wait for JavaScript rendering
                    page.wait_for_timeout(2000)
                    
                    html = page.content()
                    posts = self.parse_posts(html, self.base_url)
                    
                    # Limit to max_posts
                    posts = posts[:max_posts]
                    
                except PlaywrightTimeoutError:
                    print(f"Timeout while loading {url}")
                except Exception as e:
                    print(f"Error scraping {url}: {e}")
                finally:
                    browser.close()
        except Exception as e:
            print(f"Error initializing browser: {e}")
        
        return posts
    
    def parse_posts(self, html: str, base_url: str) -> List[Post]:
        posts = []
        soup = BeautifulSoup(html, 'lxml')
        
        # '게시글' 섹션 바로 다음의 ul li를 정확히 타겟팅
        # 루리웹 검색 결과의 게시글 섹션 구조 반영
        target_section = soup.find('div', class_='search_result_title', string=re.compile(r'게시글'))
        if not target_section:
            return []
            
        rows = target_section.find_next_sibling('ul').select('li') if target_section.find_next_sibling('ul') else []
        
        for row in rows:
            try:
                # 제목과 링크가 있는 a 태그
                title_elem = row.select_one('a.result_title') or row.select_one('a')
                if not title_elem: continue
                
                title = title_elem.get_text(strip=True)
                href = title_elem.get('href', '')
                url = urljoin("https://bbs.ruliweb.com", href) # 루리웹 게시판 도메인 대응
                
                # 게시물 형태가 아닌 검색 필터 링크 등 제외
                if 'search?' in url or not any(char.isdigit() for char in url):
                    continue

                # 조회수 추출 (루리웹 검색 결과의 텍스트 구조 파싱)
                view_count = self._parse_view_count(row.get_text())

                if title and url:
                    posts.append(Post(title=title, view_count=view_count, url=url))
            except:
                continue
        return posts


# Scraper instances
fmkorea_scraper = FmkoreaScraper()
theqoo_scraper = TheqooScraper()
ruliweb_scraper = RuliwebScraper()
