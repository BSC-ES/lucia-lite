# LUCIA alternative

- lucia_lite.py: script to get performance metrics from coupled experiments
- Final_lucia_lite_documentation.pdf: Report with detailed information on how to 
  use the tool and interpret the results
- Changes_to_oasis: Files with the changes that must be done in OASIS code 
  before using the script
- Changes_to_old_lucia: Files changes to improve and adapt the old Lucia to the 
  new OASIS files


Tool to get performance metrics from coupled experiments using OASIS

Requeriments:
- Tested with Python 3.6 - 3.8, Pandas 1.0.3 and Matplotlib 3.1.3 packages.
- Modify the specific OASIS files before running the experiment
- Have a look into the documentation :)


Manual:

On runtime/log/001 you will find all the output produced by LUCIA (lucia.Componenet_number.MPI_process)
Load python module. module add python
Execute the script:
> python lucia_lite.py

Results will be stored in lucia_lite_results and lucia_lite_plots subdirectories.

FInd some output examples on this git ([example_plots](https://earth.bsc.es/gitlab/es/lucia-alternative/tree/master/example_plots) and [example_results](https://earth.bsc.es/gitlab/es/lucia-alternative/tree/master/example_csv_results) directories)