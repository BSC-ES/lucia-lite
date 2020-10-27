# LUCIA alternative

- EC-Earth_integration: Mandatory changes to OASIS src code. Changes to the old
  Lucia tool (CERFACS) so that it is compatible with the modifications done to 
  OASIS. lucia_lite_bsc.py is the script that runs the analysis in the POST job.
- Final_lucia_lite_documentation.pdf: Report with detailed information on how to 
  use the tool and interpret the results
- lucia_lite_portable.py: Script that can run without the autousubmit 
  environment. It only needs the Oasis log files and setting the parameters 
  manually.


Tool to get performance metrics from coupled experiments using OASIS

Requeriments:
- Tested with Python 3.6 - 3.8, Pandas 1.0.3 and Matplotlib 3.1.3 packages 
  (module load gcc/5.4.0 python/3.7.4 is enough in MN4)



**If running without autosubmit:**

Overwrite the Oasis src files (oasis3-mct/lib/psmile/src/) with the files found 
[here](EC-Earth_integration/changes_to_oasis)


**If using autosubmit:**
Set the LUCIA variable to -3 in proj.conf. The tool will be executed in the POST
job. You can find the results in the runtime/log/${leg} directory. Note that 
CLEAN job will compress the results into a tgz file and move it out of the
runtime folder.

Results will be stored in lucia_lite_results and lucia_lite_plots subdirectories.

Find some output examples in the [Final_lucia_lite_documentation.pdf](documentation)