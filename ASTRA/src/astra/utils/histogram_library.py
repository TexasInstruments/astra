import os

import numpy as np
from matplotlib.figure import Figure

from robot.api.deco import library, keyword
from robot.api import logger


@library(scope='GLOBAL', version='1.0.0', doc_format='reST')
class HistogramLibrary:
    """
    = HistogramLibrary =

    Robot Framework library to parse histogram text files and save them as PNG scatter plots.

    This library provides functionality to read comma-separated latency histogram data
    from a text file and render it as a scatter plot image using Matplotlib.

    == Installation ==

    Required dependencies:
    | pip install matplotlib numpy robotframework

    == Importing ==

    | Library | HistogramLibrary |

    == Examples ==

    === Basic Usage ===
    | Save Histogram From File | results/histogram.txt | results/histogram.png |

    === Custom Output Directory ===
    | Save Histogram From File | /data/ipc_latency.txt | /data/plots/ipc_latency.png |

    == Input File Format ==

    The input file must contain comma-separated pairs of values, one per line:
    | <x_value> , <y_value>

    Example:
    | 10.5 , 200
    | 11.0 , 215
    | 12.3 , 198

    The x-axis represents latency in microseconds and the y-axis represents
    the number of roundtrips.
    """

    ROBOT_LIBRARY_SCOPE = 'GLOBAL'
    ROBOT_LIBRARY_VERSION = '1.0.0'

    def __init__(self) -> None:
        """
        Initializes the HistogramLibrary.

        Sets up the library for use in Robot Framework test cases.
        """
        logger.info("HistogramLibrary initialized")

    @keyword('Save Histogram From File')
    def save_histogram_from_file(self, input_file: str, output_filename: str) -> None:
        """
        Parses a histogram text file and saves a scatter plot as a PNG image.

        Reads comma-separated ``x, y`` pairs from the input file, plots them
        as a scatter chart with labelled axes, and writes the result to the
        specified output path. The output directory is created automatically
        if it does not already exist.

        Arguments:
        - ``input_file``: Path to the input ``.txt`` file containing histogram data
        - ``output_filename``: Full path for the output PNG file (e.g. ``results/my_plot.png``)

        Raises:
        - ``FileNotFoundError``: If the input file does not exist
        - ``ValueError``: If the input file contains no valid comma-separated data

        Examples:
        | Save Histogram From File | histogram.txt | results/histogram.png |
        | Save Histogram From File | /data/ipc_latency.txt | /data/plots/ipc_latency.png |
        """
        try:
            logger.info(f"Saving histogram from '{input_file}' to '{output_filename}'")

            if not os.path.exists(input_file):
                raise FileNotFoundError(f"Input file not found: {input_file}")

            x_data = []
            y_data = []

            with open(input_file, 'r', encoding='utf-8-sig') as f:
                for line_number, line in enumerate(f, start=1):
                    if ',' in line:
                        parts = line.split(',')
                        try:
                            x_value = float(parts[0].strip())
                            y_value = float(parts[1].strip())
                        except ValueError as exc:
                            raise ValueError(
                                f"Line {line_number} of {input_file} is not a "
                                f"'number, number' pair: {line.strip()!r}") from exc
                        x_data.append(x_value)
                        y_data.append(y_value)

            logger.info(f"Parsed {len(x_data)} data points from '{input_file}'")

            if not x_data:
                raise ValueError(f"No valid comma-separated data found in: {input_file}")

            x_array = np.array(x_data)
            y_array = np.array(y_data)

            # A Figure used directly (not through pyplot) keeps no global state,
            # needs no display, and is released when it goes out of scope.
            figure = Figure(figsize=(10, 6))
            axes = figure.subplots()
            axes.scatter(x_array, y_array)
            axes.set_xlabel("latency in usec")
            axes.set_ylabel("no of roundtrips")

            base_name = os.path.splitext(os.path.basename(input_file))[0]
            title = f"{base_name}_ipc_latency"
            axes.set_title(title)
            logger.info(f"Plot title set to '{title}'")

            output_dir = os.path.dirname(output_filename)
            if output_dir and not os.path.exists(output_dir):
                os.makedirs(output_dir)
                logger.info(f"Created output directory: {output_dir}")

            figure.savefig(output_filename, dpi=50)

            logger.info(f"Histogram plot saved successfully to '{output_filename}'")

        except FileNotFoundError as e:
            logger.error(f"File not found: {e}")
            raise
        except ValueError as e:
            logger.error(f"Value error: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error while saving histogram: {e}")
            raise RuntimeError(f"Histogram save failed: {e}") from e


if __name__ == '__main__':
    # Verification of SAVE HISTOGRAM FROM FILE with generated sample data in a
    # temporary directory. No input files are needed.
    # Run with:  python3 histogram_library.py
    import tempfile

    work_dir = tempfile.mkdtemp()
    sample = os.path.join(work_dir, "histogram.txt")
    with open(sample, "w", encoding="utf-8") as handle:
        handle.write("10.5 , 200\n11.0 , 215\n12.3 , 198\n# a line without a comma\n\n")

    histogram = HistogramLibrary()
    png_signature = b"\x89PNG\r\n\x1a\n"

    out_png = os.path.join(work_dir, "plots", "nested", "histogram.png")
    histogram.save_histogram_from_file(sample, out_png)
    with open(out_png, "rb") as image:
        assert image.read(8) == png_signature
    print("[PASS] SAVE HISTOGRAM FROM FILE writes a PNG and creates the output directory")

    histogram.save_histogram_from_file(sample, os.path.join(work_dir, "plain.png"))
    assert os.path.getsize(os.path.join(work_dir, "plain.png")) > 0
    print("[PASS] SAVE HISTOGRAM FROM FILE accepts an output file in an existing directory")

    bom_sample = os.path.join(work_dir, "bom.txt")
    with open(bom_sample, "w", encoding="utf-8-sig") as handle:
        handle.write("1,2\n3,4\n")
    histogram.save_histogram_from_file(bom_sample, os.path.join(work_dir, "bom.png"))
    print("[PASS] SAVE HISTOGRAM FROM FILE reads a file saved with a UTF-8 BOM")

    try:
        histogram.save_histogram_from_file(os.path.join(work_dir, "missing.txt"), out_png)
        raise RuntimeError("expected FileNotFoundError")
    except FileNotFoundError:
        print("[PASS] SAVE HISTOGRAM FROM FILE raises for a missing input file")

    empty = os.path.join(work_dir, "empty.txt")
    with open(empty, "w", encoding="utf-8") as handle:
        handle.write("no data here\n")
    try:
        histogram.save_histogram_from_file(empty, out_png)
        raise RuntimeError("expected ValueError for a file without data")
    except ValueError as err:
        assert "No valid comma-separated data" in str(err), err
        print("[PASS] SAVE HISTOGRAM FROM FILE raises for a file without data")

    broken = os.path.join(work_dir, "broken.txt")
    with open(broken, "w", encoding="utf-8") as handle:
        handle.write("1,2\nabc,4\n")
    try:
        histogram.save_histogram_from_file(broken, out_png)
        raise RuntimeError("expected ValueError for a malformed line")
    except ValueError as err:
        assert "Line 2" in str(err), err
        print("[PASS] SAVE HISTOGRAM FROM FILE names the malformed line")

    print("\nAll HistogramLibrary checks passed")
