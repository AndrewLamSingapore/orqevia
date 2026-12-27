"""Bounded hosted demo adapter; no private runtime or network calls."""

from scripts.public_execution_lab import execute


def run_demo(quantity: str, units: str) -> dict:
    if not isinstance(quantity, str) or not isinstance(units, str):
        raise ValueError("Use whole numbers as text.")
    return execute(quantity, units)


def main():
    import gradio as gr

    def calculate(quantity, units):
        try:
            return run_demo(quantity, units)
        except ValueError:
            raise gr.Error("Enter whole numbers from 1 to 100000.") from None
        except RuntimeError:
            raise gr.Error("Evidence verification failed.") from None

    with gr.Blocks(title="ORQEVIA Public Execution Laboratory", analytics_enabled=False) as demo:
        gr.Markdown(
            "# ORQEVIA · Public Execution Laboratory\nSynthetic batch calculation with actual unsigned evidence. No production authority, trusted signer or external execution proof."
        )
        quantity = gr.Textbox(value="800", label="Quantity", max_lines=1)
        units = gr.Textbox(value="70", label="Units per batch", max_lines=1)
        output = gr.JSON(label="Result and evidence")
        gr.Button("Execute and verify").click(calculate, [quantity, units], output, concurrency_limit=1, api_name=False)
    demo.queue(max_size=16, default_concurrency_limit=1).launch(
        server_name="0.0.0.0", server_port=7860, show_error=False, share=False
    )


if __name__ == "__main__":
    main()
