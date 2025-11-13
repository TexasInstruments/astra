import cv2
import numpy as np
from pathlib import Path

from robot.api.deco import library, keyword
from robot.api.interfaces import ListenerV3
from robot.api import logger


@library(scope='GLOBAL', version='1.0.0', doc_format='reST', listener='SELF')
class ImageComparator:
    """
    = ImageComparator Library =
    
    Robot Framework library for comparing images using computer vision techniques.
    
    This library provides functionality to compare two images for exact match or 
    similarity based on feature matching using OpenCV's ORB algorithm.
    
    == Installation ==
    
    Required dependencies:
    | pip install opencv-python numpy robotframework
    
    == Importing ==
    
    | Library | ImageComparator |
    
    == Examples ==
    
    === Basic Usage ===
    | ${result}= | Compare Images | path/to/image1.png | path/to/image2.png |
    | Should Be True | ${result} | Images should be similar |
    
    === Custom Threshold ===
    | ${result}= | Compare Images | baseline.png | screenshot.png | threshold=0.9 |
    | Should Be True | ${result} | Images should match at 90% similarity |
    
    === Exact Match Only ===
    | ${result}= | Compare Images Exactly | expected.png | actual.png |
    | Should Be True | ${result} | Images must be identical |
    
    == Algorithm Details ==
    
    The library uses a two-stage comparison process:
    
    1. **Exact Match Check**: Compares images pixel-by-pixel using bitwise XOR
    2. **Feature Matching**: Uses ORB (Oriented FAST and Rotated BRIEF) algorithm 
       to detect and match keypoints between images
    
    The similarity score is calculated as:
    ``similarity = number_of_matches / max(keypoints_in_image1, keypoints_in_image2)``
    """
    
    ROBOT_LIBRARY_SCOPE = 'GLOBAL'
    ROBOT_LIBRARY_VERSION = '1.0.0'
    
    def __init__(self) -> None:
        """
        Initializes the ImageComparator library.
        
        Sets up the library for use in Robot Framework test cases.
        """
        logger.info("ImageComparator library initialized")
        self.ROBOT_LIBRARY_LISTENER = self
    
    @keyword('Compare Images')
    def compare_images(self, img1_path: str, img2_path: str, threshold: float = 0.8) -> bool:
        """
        Compares two images for similarity using feature matching.
        
        First checks for exact pixel match, then performs feature-based comparison
        if images are not identical.
        
        Arguments:
        - ``img1_path``: Path to the first image file
        - ``img2_path``: Path to the second image file
        - ``threshold``: Similarity threshold (0.0 to 1.0). Default is 0.8 (80% similarity)
        
        Returns:
        - ``True`` if images are identical or similarity >= threshold
        - ``False`` otherwise
        
        Raises:
        - ``FileNotFoundError``: If either image file doesn't exist
        - ``ValueError``: If images cannot be loaded or threshold is invalid
        - ``RuntimeError``: If feature detection fails
        
        Examples:
        | ${result}= | Compare Images | baseline.png | current.png | | |
        | Should Be True | ${result} | | |
        | | | | | |
        | ${result}= | Compare Images | img1.jpg | img2.jpg | threshold=0.95 |
        | Should Be True | ${result} | Images should be 95% similar |
        """
        try:
            # Validate threshold
            if not 0.0 <= threshold <= 1.0:
                raise ValueError(f"Threshold must be between 0.0 and 1.0, got {threshold}")
            
            # Validate file paths
            self._validate_image_path(img1_path)
            self._validate_image_path(img2_path)
            
            # Load images
            img1 = cv2.imread(img1_path)
            img2 = cv2.imread(img2_path)
            
            if img1 is None:
                raise ValueError(f"Failed to load image: {img1_path}")
            if img2 is None:
                raise ValueError(f"Failed to load image: {img2_path}")
            
            logger.info(f"Comparing images: {img1_path} vs {img2_path}")
            logger.info(f"Image 1 shape: {img1.shape}, Image 2 shape: {img2.shape}")
            
            # Stage 1: Check for exact match
            if self._are_images_identical(img1, img2):
                logger.info("Images are identical (pixel-perfect match)")
                return True
            
            # Stage 2: Feature-based similarity check
            similarity = self._calculate_similarity(img1, img2)
            
            is_similar = similarity >= threshold
            logger.info(f"Similarity score: {similarity:.4f}, Threshold: {threshold:.4f}, Result: {is_similar}")
            
            return is_similar
            
        except FileNotFoundError as e:
            logger.error(f"File not found: {e}")
            raise
        except ValueError as e:
            logger.error(f"Value error: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error during image comparison: {e}")
            raise RuntimeError(f"Image comparison failed: {e}")
    
    @keyword('Compare Images Exactly')
    def compare_images_exactly(self, img1_path: str, img2_path: str) -> bool:
        """
        Checks if two images are pixel-perfect identical.
        
        This keyword performs only exact match comparison without feature matching.
        
        Arguments:
        - ``img1_path``: Path to the first image file
        - ``img2_path``: Path to the second image file
        
        Returns:
        - ``True`` if images are identical
        - ``False`` otherwise
        
        Raises:
        - ``FileNotFoundError``: If either image file doesn't exist
        - ``ValueError``: If images cannot be loaded
        
        Examples:
        | ${result}= | Compare Images Exactly | expected.png | actual.png |
        | Should Be True | ${result} | Images must be pixel-perfect identical |
        """
        try:
            # Validate file paths
            self._validate_image_path(img1_path)
            self._validate_image_path(img2_path)
            
            # Load images
            img1 = cv2.imread(img1_path)
            img2 = cv2.imread(img2_path)
            
            if img1 is None:
                raise ValueError(f"Failed to load image: {img1_path}")
            if img2 is None:
                raise ValueError(f"Failed to load image: {img2_path}")
            
            logger.info(f"Checking exact match: {img1_path} vs {img2_path}")
            
            is_identical = self._are_images_identical(img1, img2)
            logger.info(f"Exact match result: {is_identical}")
            
            return is_identical
            
        except FileNotFoundError as e:
            logger.error(f"File not found: {e}")
            raise
        except ValueError as e:
            logger.error(f"Value error: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error during exact comparison: {e}")
            raise RuntimeError(f"Exact comparison failed: {e}")
    
    @keyword('Get Image Similarity Score')
    def get_image_similarity_score(self, img1_path: str, img2_path: str) -> float:
        """
        Returns the similarity score between two images without threshold comparison.
        
        Arguments:
        - ``img1_path``: Path to the first image file
        - ``img2_path``: Path to the second image file
        
        Returns:
        - Float value between 0.0 and 1.0 representing similarity
        - 1.0 means identical images
        - 0.0 means completely different images
        
        Raises:
        - ``FileNotFoundError``: If either image file doesn't exist
        - ``ValueError``: If images cannot be loaded
        - ``RuntimeError``: If feature detection fails
        
        Examples:
        | ${score}= | Get Image Similarity Score | img1.png | img2.png |
        | Log | Similarity: ${score} | |
        | Should Be True | ${score} > 0.7 | Similarity should be above 70% |
        """
        try:
            # Validate file paths
            self._validate_image_path(img1_path)
            self._validate_image_path(img2_path)
            
            # Load images
            img1 = cv2.imread(img1_path)
            img2 = cv2.imread(img2_path)
            
            if img1 is None:
                raise ValueError(f"Failed to load image: {img1_path}")
            if img2 is None:
                raise ValueError(f"Failed to load image: {img2_path}")
            
            logger.info(f"Calculating similarity score: {img1_path} vs {img2_path}")
            
            # Check for exact match first
            if self._are_images_identical(img1, img2):
                logger.info("Images are identical, returning score 1.0")
                return 1.0
            
            # Calculate feature-based similarity
            similarity = self._calculate_similarity(img1, img2)
            logger.info(f"Similarity score: {similarity:.4f}")
            
            return similarity
            
        except FileNotFoundError as e:
            logger.error(f"File not found: {e}")
            raise
        except ValueError as e:
            logger.error(f"Value error: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error calculating similarity: {e}")
            raise RuntimeError(f"Similarity calculation failed: {e}")
    
    # Private helper methods
    
    def _validate_image_path(self, path: str) -> None:
        """Validates that the image file exists."""
        if not Path(path).is_file():
            raise FileNotFoundError(f"Image file not found: {path}")
    
    def _are_images_identical(self, img1: np.ndarray, img2: np.ndarray) -> bool:
        """Checks if two images are pixel-perfect identical."""
        if img1.shape != img2.shape:
            logger.debug(f"Image shapes differ: {img1.shape} vs {img2.shape}")
            return False
        
        # Use bitwise XOR to check for differences
        return not np.bitwise_xor(img1, img2).any()
    
    def _calculate_similarity(self, img1: np.ndarray, img2: np.ndarray) -> float:
        """Calculates similarity score using ORB feature matching."""
        try:
            # Initialize ORB detector
            orb = cv2.ORB_create()
            
            # Detect keypoints and compute descriptors
            kp1, des1 = orb.detectAndCompute(img1, None)
            kp2, des2 = orb.detectAndCompute(img2, None)
            
            logger.debug(f"Detected keypoints - Image1: {len(kp1)}, Image2: {len(kp2)}")
            
            # Handle cases with no features
            if des1 is None or des2 is None or len(kp1) == 0 or len(kp2) == 0:
                logger.warning("No features detected in one or both images")
                return 0.0
            
            # Match features using Brute Force Matcher
            bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
            matches = bf.match(des1, des2)
            
            logger.debug(f"Number of matches: {len(matches)}")
            
            # Calculate similarity ratio
            max_keypoints = max(len(kp1), len(kp2))
            if max_keypoints == 0:
                return 0.0
            
            similarity = len(matches) / max_keypoints
            return min(similarity, 1.0)  # Cap at 1.0
            
        except cv2.error as e:
            logger.error(f"OpenCV error during feature matching: {e}")
            raise RuntimeError(f"Feature matching failed: {e}")
        except Exception as e:
            logger.error(f"Unexpected error during similarity calculation: {e}")
            raise RuntimeError(f"Similarity calculation failed: {e}")
    
    # Listener interface methods (optional)
    
    def start_suite(self, data, result):
        """Called when a test suite starts."""
        logger.info(f"ImageComparator: Suite '{data.name}' started")
    
    def end_suite(self, data, result):
        """Called when a test suite ends."""
        logger.info(f"ImageComparator: Suite '{data.name}' ended")


if __name__ == '__main__':
    """
    Standalone testing example.
    
    Usage:
        python ImageComparator.py
    """
    print("=" * 60)
    print("ImageComparator - Standalone Test")
    print("=" * 60)
    
    # Create instance
    ic = ImageComparator()
    
    # Example paths (update these with your actual image paths)
    img1_path = '/home/prudhvi/Downloads/Delete/output.jpeg'
    img2_path = '/home/prudhvi/Downloads/Delete/output.jpeg'
    
    try:
        # Test 1: Compare images with default threshold
        print("\n[Test 1] Comparing images with default threshold (0.8)...")
        result = ic.compare_images(img1_path, img2_path)
        print(f"Result: {result}")
        
        # Test 2: Get similarity score
        print("\n[Test 2] Getting similarity score...")
        score = ic.get_image_similarity_score(img1_path, img2_path)
        print(f"Similarity Score: {score:.4f}")
        
        # Test 3: Compare images with custom threshold
        print("\n[Test 3] Comparing images with threshold 0.95...")
        result = ic.compare_images(img1_path, img2_path, threshold=0.95)
        print(f"Result: {result}")
        
        # Test 4: Exact match check
        print("\n[Test 4] Checking for exact match...")
        result = ic.compare_images_exactly(img1_path, img2_path)
        print(f"Exact Match: {result}")
        
    except FileNotFoundError as e:
        print(f"Error: {e}")
        print("\nPlease update the image paths in the __main__ section with valid file paths.")
    except Exception as e:
        print(f"Error: {e}")
    
    print("\n" + "=" * 60)