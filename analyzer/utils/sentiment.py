"""
Sentiment analysis utility for Korean text using Hugging Face transformers.
"""
from typing import List, Dict
from transformers import pipeline
import torch


class SentimentAnalyzer:
    """Sentiment analyzer for Korean community text."""
    
    def __init__(self, model_name: str = "beomi/KcBERT-base"):
        """
        Initialize the sentiment analyzer.
        
        Args:
            model_name: Hugging Face model name (default: beomi/KcBERT-base)
        """
        self.model_name = model_name
        self.classifier = None
        self._initialize_classifier()
    
    def _initialize_classifier(self):
        """Initialize the sentiment classification pipeline."""
        try:
            # Use text-classification pipeline
            # KcBERT is a classification model, we'll use it for sentiment
            self.classifier = pipeline(
                "text-classification",
                model=self.model_name,
                device=0 if torch.cuda.is_available() else -1,
                return_all_scores=True
            )
        except Exception as e:
            print(f"Error initializing sentiment analyzer: {e}")
            # Fallback: try without GPU
            try:
                self.classifier = pipeline(
                    "text-classification",
                    model=self.model_name,
                    device=-1,
                    return_all_scores=True
                )
            except Exception as e2:
                print(f"Error initializing sentiment analyzer (CPU fallback): {e2}")
                self.classifier = None
    
    def analyze_sentiment(self, text: str) -> Dict[str, float]:
        """
        Analyze sentiment of a single text.
        
        Args:
            text: Text to analyze
            
        Returns:
            Dictionary with 'positive' and 'negative' scores (0-1)
        """
        if not self.classifier or not text:
            return {'positive': 0.5, 'negative': 0.5}
        
        try:
            results = self.classifier(text)
            
            # Handle different model output formats
            if isinstance(results, list) and len(results) > 0:
                # Get the first result (list of scores)
                scores = results[0] if isinstance(results[0], list) else results
                
                # Convert to positive/negative format
                positive_score = 0.5
                negative_score = 0.5
                
                for score_dict in scores:
                    label = str(score_dict.get('label', '')).lower()
                    score = score_dict.get('score', 0.0)
                    
                    # Handle various label formats (English, Korean, numeric)
                    if any(keyword in label for keyword in ['pos', 'positive', '긍정', '1', 'positive']):
                        positive_score = score
                    elif any(keyword in label for keyword in ['neg', 'negative', '부정', '0', 'negative']):
                        negative_score = score
                
                # Normalize to ensure they sum to 1
                total = positive_score + negative_score
                if total > 0:
                    positive_score = positive_score / total
                    negative_score = negative_score / total
                
                return {
                    'positive': float(positive_score),
                    'negative': float(negative_score)
                }
            
        except Exception as e:
            print(f"Error analyzing sentiment: {e}")
        
        return {'positive': 0.5, 'negative': 0.5}
    
    def analyze_batch(self, texts: List[str]) -> List[Dict[str, float]]:
        """
        Analyze sentiment of multiple texts.
        
        Args:
            texts: List of texts to analyze
            
        Returns:
            List of dictionaries with 'positive' and 'negative' scores
        """
        if not self.classifier or not texts:
            return [{'positive': 0.5, 'negative': 0.5} for _ in texts]
        
        results = []
        for text in texts:
            result = self.analyze_sentiment(text)
            results.append(result)
        
        return results
    
    def analyze_titles(self, titles: List[str]) -> Dict[str, float]:
        """
        Analyze a list of titles and return average sentiment percentages.
        
        Args:
            titles: List of post titles
            
        Returns:
            Dictionary with 'positive' and 'negative' percentages (0-100)
        """
        if not titles:
            return {'positive': 50.0, 'negative': 50.0}
        
        # Filter out empty titles
        valid_titles = [title for title in titles if title and title.strip()]
        
        if not valid_titles:
            return {'positive': 50.0, 'negative': 50.0}
        
        # Analyze all titles
        sentiment_results = self.analyze_batch(valid_titles)
        
        # Calculate averages
        total_positive = sum(result['positive'] for result in sentiment_results)
        total_negative = sum(result['negative'] for result in sentiment_results)
        
        count = len(sentiment_results)
        avg_positive = (total_positive / count) * 100
        avg_negative = (total_negative / count) * 100
        
        return {
            'positive': round(avg_positive, 2),
            'negative': round(avg_negative, 2)
        }


# Global analyzer instance (lazy initialization)
_sentiment_analyzer = None


def get_sentiment_analyzer() -> SentimentAnalyzer:
    """Get or create the global sentiment analyzer instance."""
    global _sentiment_analyzer
    if _sentiment_analyzer is None:
        _sentiment_analyzer = SentimentAnalyzer()
    return _sentiment_analyzer
