mod image_ops;
mod output;
mod tiling;

use anyhow::Result;
use clap::{Parser, Subcommand, ValueEnum};
use output::print_json;
use std::path::PathBuf;
use tracing_subscriber::EnvFilter;

#[derive(Parser)]
#[command(
    name = "vtd",
    version,
    about = "Agent-first PBR texture toolkit: seamless tiling and PBR channel utilities"
)]
struct Cli {
    /// Emit indented JSON for human inspection.
    #[arg(long, global = true)]
    pretty: bool,
    /// Enable detailed logs on stderr.
    #[arg(short, long, global = true)]
    verbose: bool,
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Convert or validate seamlessly tileable textures.
    Seamless {
        #[command(subcommand)]
        command: SeamlessCommand,
    },
    /// Detect visible repetition (tiling) in a texture map.
    Tiling {
        #[command(subcommand)]
        command: TilingCommand,
    },
    /// PBR channel utilities.
    Pbr {
        #[command(subcommand)]
        command: PbrCommand,
    },
}

#[derive(Subcommand)]
enum SeamlessCommand {
    /// Convert an input image into a seamlessly tileable texture.
    Fix {
        input: PathBuf,
        output: PathBuf,
        #[arg(long, value_enum, default_value = "periodic")]
        method: SeamlessMethod,
        /// Edge blend width for the blend method.
        #[arg(long, default_value_t = 0.125)]
        feather: f32,
    },
    /// Measure wrap-edge discontinuity against interior texture gradients.
    Check { input: PathBuf },
}

#[derive(Subcommand)]
enum TilingCommand {
    /// Score how strongly the image repeats (score 0..1, verdict, repeat offset in pixels).
    Check { input: PathBuf },
}

#[derive(Subcommand)]
enum PbrCommand {
    /// Generate tangent-space normal and 16-bit height maps from a height source.
    Normal {
        input: PathBuf,
        output: PathBuf,
        #[arg(long, default_value_t = 2.0)]
        strength: f32,
        #[arg(long)]
        invert_y: bool,
    },
    /// Pack ambient occlusion, roughness, and metallic into one texture.
    PackOrm {
        #[arg(long)]
        ao: Option<PathBuf>,
        #[arg(long)]
        roughness: PathBuf,
        #[arg(long)]
        metallic: Option<PathBuf>,
        #[arg(long)]
        output: PathBuf,
        #[arg(long, default_value_t = 1.0)]
        default_ao: f32,
        #[arg(long, default_value_t = 0.0)]
        default_metallic: f32,
    },
}

#[derive(Clone, Copy, Debug, ValueEnum)]
enum SeamlessMethod {
    /// Periodic-plus-smooth frequency decomposition.
    Periodic,
    /// Wrapped edge crossfade with exact border matching.
    Blend,
    /// Four-way mirrored tile; doubles width and height.
    Mirror,
}

fn main() -> Result<()> {
    let cli = Cli::parse();
    init_logging(cli.verbose);

    match cli.command {
        Command::Seamless { command } => match command {
            SeamlessCommand::Fix {
                input,
                output,
                method,
                feather,
            } => {
                let method = match method {
                    SeamlessMethod::Periodic => image_ops::SeamlessMethod::Periodic,
                    SeamlessMethod::Blend => image_ops::SeamlessMethod::Blend,
                    SeamlessMethod::Mirror => image_ops::SeamlessMethod::Mirror,
                };
                print_json(
                    &image_ops::make_seamless(&input, &output, method, feather)?,
                    cli.pretty,
                )
            }
            SeamlessCommand::Check { input } => {
                print_json(&image_ops::check_seamless(&input)?, cli.pretty)
            }
        },
        Command::Tiling { command } => match command {
            TilingCommand::Check { input } => {
                print_json(&tiling::check_tiling(&input)?, cli.pretty)
            }
        },
        Command::Pbr { command } => match command {
            PbrCommand::Normal {
                input,
                output,
                strength,
                invert_y,
            } => print_json(
                &image_ops::normal_from_height(&input, &output, strength, invert_y)?,
                cli.pretty,
            ),
            PbrCommand::PackOrm {
                ao,
                roughness,
                metallic,
                output,
                default_ao,
                default_metallic,
            } => {
                let options = image_ops::OrmOptions {
                    ao,
                    roughness,
                    metallic,
                    output,
                    default_ao,
                    default_metallic,
                };
                print_json(&image_ops::pack_orm(options)?, cli.pretty)
            }
        },
    }
}

fn init_logging(verbose: bool) {
    let filter = if verbose {
        "vibe_texture_designer=debug"
    } else {
        "vibe_texture_designer=warn"
    };
    tracing_subscriber::fmt()
        .with_env_filter(
            EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new(filter)),
        )
        .with_writer(std::io::stderr)
        .with_target(true)
        .without_time()
        .init();
}
