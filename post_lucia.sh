#!/usr/bin/env bash

set -euo pipefail

usage() {
    cat <<'EOF'
Usage: post_lucia.sh [options]

Options:
  --coupler oasis|yac           Coupler trace format (default: oasis)
  --data-path PATH              Existing input directory; required for YAC
  --remote-dir PATH             OASIS runtime copied when data-path is omitted
  --method average|minmax       Analysis method (default: average)
  --ignore-init-ts N            Initial coupling steps to ignore
  --ignore-end-ts N             Final coupling steps to ignore
  --num-ts-print N              Coupling steps analyzed in detail
  --component-nthreads C=N      YAC thread override; repeat as needed
  --generate-plots true|false   Generate plots (default: false)
  -h, --help                    Show this help
EOF
}

main() {
    local script_path repo_dir coupler data_path remote_dir method
    local ignore_init_ts ignore_end_ts num_ts_print generate_plots toy_model
    local data_path_supplied=false
    local -a component_nthreads=()

    script_path=$(readlink -f "${BASH_SOURCE[0]}")
    repo_dir=$(dirname "${script_path}")
    coupler=oasis
    data_path=""
    remote_dir=/gpfs/scratch/bsc32/bsc335617/ece4-platforms/.out/19900101/fc00/runtime
    method=average
    ignore_init_ts=""
    ignore_end_ts=""
    num_ts_print=""
    generate_plots=false
    toy_model=false

    while (($#)); do
        case "$1" in
            --coupler)
                coupler=$2
                shift 2
                ;;
            --data-path|--data_path)
                data_path=$2
                data_path_supplied=true
                shift 2
                ;;
            --remote-dir)
                remote_dir=$2
                shift 2
                ;;
            --method)
                method=$2
                shift 2
                ;;
            --ignore-init-ts)
                ignore_init_ts=$2
                shift 2
                ;;
            --ignore-end-ts)
                ignore_end_ts=$2
                shift 2
                ;;
            --num-ts-print)
                num_ts_print=$2
                shift 2
                ;;
            --component-nthreads)
                component_nthreads+=("$2")
                shift 2
                ;;
            --generate-plots)
                generate_plots=$2
                shift 2
                ;;
            -h|--help)
                usage
                return
                ;;
            *)
                echo "ERROR: unknown argument: $1" >&2
                usage >&2
                return 2
                ;;
        esac
    done

    if [[ ${coupler} != oasis && ${coupler} != yac ]]; then
        echo "ERROR: coupler must be oasis or yac." >&2
        return 2
    fi

    local -a components_to_ignore=()
    if [[ ${coupler} == oasis ]]; then
        ignore_init_ts=${ignore_init_ts:-15}
        ignore_end_ts=${ignore_end_ts:-15}
        num_ts_print=${num_ts_print:-500}
        components_to_ignore=(RNFMAP xios.x lpjg)

        if [[ ${data_path_supplied} == false ]]; then
            data_path=${PWD}/.out/ece4-intel-classic-ompi
            rm -rf "${data_path}"
            mkdir -p "${data_path}"
            rsync --archive --verbose --compress "${remote_dir}/log/001/" "${data_path}/"
        fi
    else
        ignore_init_ts=${ignore_init_ts:-0}
        ignore_end_ts=${ignore_end_ts:-0}
        num_ts_print=${num_ts_print:-4}
        if [[ ${data_path_supplied} == false ]]; then
            echo "ERROR: --data-path is required for YAC." >&2
            return 2
        fi
    fi

    if [[ ! -d ${data_path} ]]; then
        echo "ERROR: data path does not exist: ${data_path}" >&2
        return 2
    fi

    local -a args=(
        --coupler "${coupler}"
        --data_path "${data_path}"
        "${method}" "${ignore_init_ts}" "${ignore_end_ts}" "${num_ts_print}"
        --toy_model "${toy_model}"
        --generate_plots "${generate_plots}"
    )
    if ((${#components_to_ignore[@]})); then
        args+=(--components_to_ignore "${components_to_ignore[@]}")
    fi
    if ((${#component_nthreads[@]})); then
        args+=(--component_nthreads "${component_nthreads[@]}")
    fi

    echo "Starting lucia_lite ${coupler} analysis"
    echo "Python: $(command -v python)"
    python "${repo_dir}/lucia_lite_v2.py" "${args[@]}" > "${data_path}/lucia_logs.out"
    echo "POST_LUCIA done"
}

main "$@"
