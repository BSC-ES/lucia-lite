# LUCIA alternative

Since LUCIA is still not prepared for a detailed profiling analysis with EC-Earth and is somehow a black box, this code can help to post-process the information that LUCIA/OASIS is providing.

Requeriments: tested with Python 3.6.1. Pandas library needed.

Manual:

On runtime/log/001 you will find all the output produced by LUCIA (lucia.Componenet_number.MPI_process)
Load python module. module add python
Execute lucia_output.py. python lucia_output.py

Results in csv_results and plot directories.

