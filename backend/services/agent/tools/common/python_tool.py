import base64
import contextlib
import io

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

# Use non-interactive backend to prevent GUI windows on server/headless environments
matplotlib.use("Agg")


class PythonAnalysisTool:
    """
    Executes Python code for data analysis and visualization.

    Acts as a secure(ish) local REPL for the Agent to perform mathematical calculations,
    dataframe updates, and plotting. Captures stdout and matplotlib figures.

    Attributes:
        globals (dict): Persistent execution context dictionary
                        (simulating a Jupyter kernel).
    """

    def __init__(self):
        # Initialize context with common data science libraries
        self.globals = {"pd": pd, "np": np, "plt": plt, "sns": sns}

    def execute_code(self, code: str) -> dict:
        """
        Executes the provided Python code string in the persistent context.

        Args:
            code: The raw Python code to execute.

        Returns:
            A dictionary containing stdout 'output', 'error' message, and base64 'images'.
        """
        stdout_buffer = io.StringIO()
        plt.clf()
        plt.close("all")  # Ensure clean slate for plotting

        images = []
        error_msg = None

        try:
            with contextlib.redirect_stdout(stdout_buffer):
                # exec() is unsafe in production against malicious input,
                # but acceptable for a local agent tool pattern.
                exec(code, self.globals)

            # Capture any generated plots
            if plt.get_fignums():
                fig = plt.gcf()
                img_bytes = io.BytesIO()
                fig.savefig(img_bytes, format="png", bbox_inches="tight")
                img_bytes.seek(0)
                b64_str = base64.b64encode(img_bytes.read()).decode("utf-8")
                images.append(b64_str)
                plt.close(fig)

        except Exception as e:
            # Catch both SyntaxError and Runtime Exceptions
            error_msg = f"{type(e).__name__}: {str(e)}"

        output = stdout_buffer.getvalue()

        return {"output": output, "error": error_msg, "images": images}
