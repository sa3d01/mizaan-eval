from pathlib import Path
from typing import Annotated

import typer
from mizaan_core.pack_validation import validate_pack

app = typer.Typer(help="Evaluate Arabic language applications.")
pack = typer.Typer(help="Work with evaluation packs.")
app.add_typer(pack, name="pack")


@pack.command()
def validate(
    directory: Annotated[Path, typer.Argument(help="Directory containing pack.yaml.")],
) -> None:
    """Check a pack manifest and its case files."""
    errors = validate_pack(directory)
    if errors:
        for message in errors:
            typer.echo(message, err=True)
        raise typer.Exit(code=1)
    typer.echo(f"Valid pack: {directory}")
