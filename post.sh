#!/bin/bash

module add python

# Get the number of components
end="$(ls -1q lucia.*.000000 | wc -l)"

# Append all the files corresponding to the same model to outfile
for ((i=1; i<=end; i++)); do
	outfile=lucia.0$i.out
	for file in lucia.0$i.0*; do
			echo $file
			cat $file >> $outfile
	done
	echo "Resulting file: $outfile"
	#Subsitute the space between MPI and Put/Get (eazy to manage in the lucia_output.py script)
	sed -i 's/MPI /MPI_/g' $i
done

#run the python script
python ./lucia_output.py

exit 0

#This will create a csv file for each component (excluding IO servers) involved in the coupling
#with a lot of information. Just check it out!