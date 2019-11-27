# LUCIA alternative

Since LUCIA is still not prepared for a detailed profiling analysis with EC-Earth and is somehow a black box, this code can help to post-process the information that LUCIA/OASIS is providing.

Requeriments: tested with Python 3.6.1. Pandas and matplotlib libraries are needed.

Manual:

On runtime/log/001 you will find all the output produced by LUCIA (lucia.Componenet_number.MPI_process)
Load python module. module add python
Execute lucia_output.py.:
>  python lucia_output.py

Results will be stored in csv_results and plot directories.

Infomration given for each component:

**CSV:**

*  Fieds used by the component (Origin component, Operation, Field_id, Fields, Destination component) 
ctm5mp,RC,9,C_LNSP,ATMIFS
*  Time spent in the coupling of each field (Field_id, Interpolation, MPI_put, MPI_get, Total)
6,0.24294281005859375,0.03125762939453125,0.0,0.274200439453125
7,0.22626495361328125,0.02753448486328125,0.0,0.2537994384765625
*  The sum of the above
*  Time of each timestep (timestep_number, computing_time, coupling_time)
1,209.93779015541077,14.63017988204956
2,23.169059991836548,14.116719961166382
3,23.171159982681274,14.01947021484375
*  Overhead due to other components (Interpolation, MPI_put, MPI_get)
RNFMAP,0.0,0.0,0.0
ATMIFS,0.0,0.0,49.07793045043945

**Plots**

*  Total component vs coupling time
*  Component timesteps
*  Coupling steps
*  Dependencies