# LUCIA alternative

Since LUCIA is still not prepared for a detailed profiling analysis with EC-Earth and is somehow a black box, this code can help to post-process the information that LUCIA/OASIS is providing.

Requeriments: tested with Python 3.6.1. Pandas and matplotlib libraries are needed.

Manual:

On runtime/log/001 you will find all the output produced by LUCIA (lucia.Componenet_number.MPI_process)
Load python module. module add python
Execute lucia_output.py.:
> python lucia_output.py

Results will be stored in csv_results and plot directories.

Infomration given for each component:

**CSV:**

*  Fieds used by the component 

(Origin component, Operation, Field_id, Fields, Destination component) 

ctm5mp, RC, 9, C_LNSP, ATMIFS
*  Time spent in the coupling of each field

(Field_id, Interpolation, MPI_put, MPI_get, Total)

6, 0.2429, 0.0312, 0.0, 0.2742

7, 0.2262, 0.0275, 0.0, 0.2537
*  The sum of the above
*  Time of each timestep

(timestep_number, computing_time, coupling_time)

1, 209.9377, 14.6301

2, 23.16905, 14.1167

3, 23.17115, 14.0194
*  Overhead due to other components

(Interpolation, MPI_put, MPI_get)

RNFMAP, 0.0, 0.0, 0.0

ATMIFS, 0.0, 0.0, 49.0779

**Plots**

*  Total component vs coupling time
*  Component timesteps
*  Coupling steps
*  Dependencies

FInd some output examples on this git ([plots](https://earth.bsc.es/gitlab/es/lucia-alternative/tree/master/example_plots) and [csv_results](https://earth.bsc.es/gitlab/es/lucia-alternative/tree/master/example_csv_results) directories)